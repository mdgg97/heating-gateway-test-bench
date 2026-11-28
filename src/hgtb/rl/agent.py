"""Tabellarisches Q-Learning (Watkins) mit ε-greedy-Exploration.

Lernrate je (Zustand, Aktion) nach Besuchszahl: α = max(α_min, n^-0.6). Das
konvergiert in der stochastischen Umgebung (zufälliges Wetter) deutlich
stabiler als ein festes α.

Die Q-Tabelle ist klein (7 × 5 × 6 Zustände × 6 Aktionen) und lässt sich als
C-Header exportieren, damit die gelernte Strategie ohne ML-Bibliothek auf dem
ESP32 läuft (siehe docs/esp32.md).
"""

from __future__ import annotations

import json
import random
from collections.abc import Callable
from dataclasses import dataclass, field
from itertools import product
from pathlib import Path

from .env import _ERR_EDGES, _HOUR_EDGES, _OUTDOOR_EDGES, ACTIONS_K, BASELINE_ACTION, HeatingEnv

State = tuple[int, int, int]
STATE_SHAPE = (len(_ERR_EDGES) + 1, len(_OUTDOOR_EDGES) + 1, len(_HOUR_EDGES) + 1)


@dataclass
class QLearningAgent:
    n_actions: int = len(ACTIONS_K)
    alpha_min: float = 0.02
    gamma: float = 0.95
    epsilon_start: float = 1.0
    epsilon_end: float = 0.02
    seed: int = 0
    q: dict[State, list[float]] = field(default_factory=dict)
    visits: dict[tuple[State, int], int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self._rng = random.Random(self.seed)

    def values(self, state: State) -> list[float]:
        if state not in self.q:
            # Optimistisch neutral; leichte Bevorzugung der Heizkurve (Aktion 0 K)
            row = [0.0] * self.n_actions
            row[BASELINE_ACTION] = 1e-6
            self.q[state] = row
        return self.q[state]

    def greedy(self, state: State) -> int:
        row = self.values(state)
        return max(range(self.n_actions), key=row.__getitem__)

    def act(self, state: State, epsilon: float) -> int:
        if self._rng.random() < epsilon:
            return self._rng.randrange(self.n_actions)
        return self.greedy(state)

    def update(self, s: State, a: int, r: float, s2: State, done: bool) -> None:
        target = r if done else r + self.gamma * max(self.values(s2))
        n = self.visits[(s, a)] = self.visits.get((s, a), 0) + 1
        alpha = max(self.alpha_min, n**-0.6)
        row = self.values(s)
        row[a] += alpha * (target - row[a])

    def train(self, env: HeatingEnv, episodes: int, seed_offset: int = 0) -> list[float]:
        returns = []
        for ep in range(episodes):
            frac = ep / max(1, episodes - 1)
            epsilon = self.epsilon_start + (self.epsilon_end - self.epsilon_start) * frac
            state, _ = env.reset(seed=seed_offset + ep)
            total, done = 0.0, False
            while not done:
                action = self.act(state, epsilon)
                nxt, reward, terminated, truncated, _ = env.step(action)
                done = terminated or truncated
                self.update(state, action, reward, nxt, terminated)
                state, total = nxt, total + reward
            returns.append(total)
        return returns

    # -- Persistenz / Export ------------------------------------------------ #

    def to_json(self, path: str | Path) -> None:
        data = {",".join(map(str, k)): v for k, v in sorted(self.q.items())}
        Path(path).write_text(json.dumps({"actions_k": ACTIONS_K, "q": data}, indent=1), encoding="utf-8")

    @classmethod
    def from_json(cls, path: str | Path) -> QLearningAgent:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        agent = cls(n_actions=len(data["actions_k"]))
        agent.q = {tuple(int(x) for x in k.split(",")): v for k, v in data["q"].items()}
        return agent

    def policy_table(self) -> list[int]:
        """Greedy-Aktion je Zustand, flach in C-Reihenfolge [err][outdoor][hour]."""
        return [self.greedy(s) for s in product(*(range(n) for n in STATE_SHAPE))]

    def to_c_header(self) -> str:
        table = self.policy_table()
        offsets = ", ".join(f"{a:.1f}f" for a in ACTIONS_K)
        rows = ",\n    ".join(", ".join(str(a) for a in table[i:i + 12]) for i in range(0, len(table), 12))
        e, o, h = STATE_SHAPE
        return (
            "// Automatisch erzeugt von hgtb.rl (Q-Learning). Nicht von Hand bearbeiten.\n"
            "#pragma once\n#include <stdint.h>\n\n"
            f"#define RL_ERR_BINS {e}\n#define RL_OUTDOOR_BINS {o}\n#define RL_HOUR_BINS {h}\n\n"
            f"static const float RL_ERR_EDGES[] = {{{', '.join(f'{x:.1f}f' for x in _ERR_EDGES)}}};\n"
            f"static const float RL_OUTDOOR_EDGES[] = {{{', '.join(f'{x:.1f}f' for x in _OUTDOOR_EDGES)}}};\n"
            f"static const uint8_t RL_HOUR_EDGES[] = {{{', '.join(str(x) for x in _HOUR_EDGES)}}};\n"
            f"static const float RL_ACTION_OFFSET_K[] = {{{offsets}}};\n\n"
            f"// Index = (err * RL_OUTDOOR_BINS + outdoor) * RL_HOUR_BINS + hour\n"
            f"static const uint8_t RL_POLICY[{len(table)}] = {{\n    {rows}\n}};\n"
        )


@dataclass
class EvalResult:
    reward: float
    energy_kwh: float
    discomfort_kh: float


def evaluate(env: HeatingEnv, policy: Callable[[State], int], seeds: range) -> EvalResult:
    """Mittelwerte je Episode über die angegebenen Seeds."""
    reward = energy = discomfort = 0.0
    for seed in seeds:
        state, _ = env.reset(seed=seed)
        done = False
        while not done:
            state, r, terminated, truncated, info = env.step(policy(state))
            done = terminated or truncated
            reward += r
            energy += info["energy_kwh"]
            discomfort += info["discomfort_kh"]
    n = len(seeds)
    return EvalResult(reward / n, energy / n, discomfort / n)


def baseline_policy(_state: State) -> int:
    """Reine Heizkurve (Versatz 0 K) als Vergleich."""
    return BASELINE_ACTION
