"""RL-Umgebung: Agent korrigiert den Vorlauf-Sollwert der Heizkurve.

API wie Gymnasium (``reset(seed) -> (obs, info)``,
``step(action) -> (obs, reward, terminated, truncated, info)``), aber ohne
Abhängigkeit; die Beobachtung ist ein diskreter Zustand (Tupel) für
tabellarisches Q-Learning.

* Aktion: Versatz auf den Heizkurven-Sollwert des ``HeatingControllerSim``
  (``ACTIONS_K``), geschrieben in Register 105 ``flow_offset``; z. B. -4 K =
  Vorlauf 4 K kälter als die Kurve (nie unter Raumsoll, nie über Max.).
* Belohnung je Schritt: -(Wärmekosten) - Komfortstrafe
  (Kelvinstunden unter Raumsoll - Toleranz).
* Entscheidung stündlich (intern 60-s-Integration), Episode 3 Tage, Außentemperatur mit Tagesgang.
* Zeitprogramm: Komfort 06–22 Uhr, sonst Eco (Nachtabsenkung).
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

from ..controller import HeatingControllerSim
from .building import BuildingModel

ACTIONS_K: tuple[float, ...] = (-8.0, -4.0, -2.0, 0.0, 4.0, 8.0)
BASELINE_ACTION = ACTIONS_K.index(0.0)

_ERR_EDGES = (-1.5, -0.5, 0.0, 0.5, 1.5, 3.0)     # Raum-Ist minus Raum-Soll in K
_OUTDOOR_EDGES = (-5.0, 0.0, 5.0, 10.0)           # °C
_HOUR_EDGES = (4, 6, 9, 17, 22)                   # Tagesabschnitte


def _bin(value: float, edges: tuple[float, ...]) -> int:
    for i, edge in enumerate(edges):
        if value < edge:
            return i
    return len(edges)


@dataclass
class EnvConfig:
    step_s: float = 3600.0
    episode_days: int = 3
    heat_price_per_kwh: float = 0.12
    comfort_penalty_per_kh: float = 2.0
    comfort_tolerance_k: float = 0.5
    comfort_start_h: int = 6
    comfort_end_h: int = 22
    outdoor_base_range_c: tuple[float, float] = (-8.0, 10.0)
    outdoor_daily_amplitude_k: float = 4.0


@dataclass
class HeatingEnv:
    config: EnvConfig = field(default_factory=EnvConfig)

    def __post_init__(self) -> None:
        self.controller = HeatingControllerSim()
        self.building = BuildingModel()
        self._rng = random.Random(0)
        self._t_s = 0.0
        self._outdoor_base = 0.0
        self._phase = 0.0

    @property
    def n_actions(self) -> int:
        return len(ACTIONS_K)

    @property
    def max_steps(self) -> int:
        return int(self.config.episode_days * 86400 / self.config.step_s)

    # -- Umgebung ----------------------------------------------------------- #

    def hour(self) -> float:
        return (self._t_s / 3600.0) % 24

    def outdoor_temp(self) -> float:
        # Minimum gegen 05 Uhr, Maximum gegen 17 Uhr
        daily = -math.cos(2 * math.pi * (self.hour() - 5) / 24)
        return self._outdoor_base + self.config.outdoor_daily_amplitude_k * daily + self._phase

    def room_setpoint(self) -> float:
        return self.controller.room_setpoint() or 0.0

    def _sync_controller(self) -> None:
        cfg = self.config
        self.controller.outdoor_temp_c = self.outdoor_temp()
        self.controller.daytime = cfg.comfort_start_h <= self.hour() < cfg.comfort_end_h

    def observe(self) -> tuple[int, int, int]:
        error = self.building.room_temp_c - self.room_setpoint()
        return (
            _bin(error, _ERR_EDGES),
            _bin(self.outdoor_temp(), _OUTDOOR_EDGES),
            _bin(self.hour(), _HOUR_EDGES),
        )

    def reset(self, seed: int | None = None) -> tuple[tuple[int, int, int], dict]:
        if seed is not None:
            self._rng = random.Random(seed)
        lo, hi = self.config.outdoor_base_range_c
        self._outdoor_base = self._rng.uniform(lo, hi)
        self._phase = 0.0
        self._t_s = 0.0
        self.building = BuildingModel(room_temp_c=self._rng.uniform(17.0, 21.0))
        self._steps = 0
        self._sync_controller()
        return self.observe(), {}

    def supply_temp(self, action: int) -> float:
        """Aktion wie im Feld über Modbus-Register 105 (flow_offset) schreiben."""
        self.controller.write("flow_offset", ACTIONS_K[action])
        return self.controller.read("flow_setpoint")

    def step(self, action: int):
        if not 0 <= action < self.n_actions:
            raise ValueError(f"Aktion {action} ungültig")
        cfg = self.config
        supply = self.supply_temp(action)
        energy_wh = self.building.step(supply, self.outdoor_temp(), cfg.step_s)

        self._t_s += cfg.step_s
        self._steps += 1
        # langsame Wetteränderung (Zufallsweg, ±0,1 K je Schritt)
        self._phase += self._rng.uniform(-0.1, 0.1)
        self._sync_controller()

        deficit_k = max(0.0, self.room_setpoint() - cfg.comfort_tolerance_k - self.building.room_temp_c)
        discomfort_kh = deficit_k * cfg.step_s / 3600.0
        cost = energy_wh / 1000.0 * cfg.heat_price_per_kwh
        reward = -cost - cfg.comfort_penalty_per_kh * discomfort_kh
        truncated = self._steps >= self.max_steps
        info = {
            "energy_kwh": energy_wh / 1000.0,
            "discomfort_kh": discomfort_kh,
            "supply_temp_c": supply,
            "room_temp_c": self.building.room_temp_c,
        }
        return self.observe(), reward, False, truncated, info
