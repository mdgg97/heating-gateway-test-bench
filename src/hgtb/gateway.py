"""Gateway-Logik (Prüfling): pollt Zähler, wiederholt bei Störungen und prüft
die Messwerte auf Plausibilität.
"""

from __future__ import annotations

import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum

from .bus import SimulatedBus
from .mbus import (
    C_REQ_UD2,
    C_REQ_UD2_FCB,
    C_RSP_UD,
    C_SND_NKE,
    AckFrame,
    ChecksumError,
    LongFrame,
    MBusError,
    ShortFrame,
    decode_frame,
    parse_rsp_ud,
)


class Alarm(str, Enum):
    NO_RESPONSE = "no_response"
    CHECKSUM_ERROR = "checksum_error"
    FRAME_ERROR = "frame_error"
    FROZEN_COUNTER = "frozen_counter"
    COUNTER_REGRESSION = "counter_regression"
    SWAPPED_SENSORS = "swapped_sensors"


@dataclass(frozen=True)
class MeterReading:
    address: int
    serial: int
    manufacturer: str
    access_no: int
    energy_wh: float
    volume_m3: float
    power_w: float
    volume_flow_m3h: float
    flow_temp_c: float
    return_temp_c: float


@dataclass
class PollResult:
    address: int
    reading: MeterReading | None
    alarms: set[Alarm]
    attempts: int

    @property
    def ok(self) -> bool:
        return self.reading is not None and not self.alarms


@dataclass
class _MeterState:
    fcb: bool = False
    last_energy_wh: float | None = None
    last_poll_s: float | None = None
    stalled_polls: int = 0
    expected_since_change_wh: float = 0.0


ENERGY_REGISTER_MAX_WH = 10**8  # 8-stelliges BCD-Zählwerk


_REQUIRED = ("energy", "volume", "power", "volume_flow", "flow_temp", "return_temp")


@dataclass
class Gateway:
    bus: SimulatedBus
    retries: int = 2
    frozen_after_polls: int = 3
    min_power_w: float = 100.0
    temp_hysteresis_k: float = 0.5
    # Eingefroren erst, wenn seit der letzten Änderung rechnerisch mindestens so
    # viel Energie hätte gezählt werden müssen (Auflösung des Zählwerks: 1 Wh).
    frozen_min_expected_wh: float = 10.0
    clock: Callable[[], float] = time.monotonic
    stats: Counter = field(default_factory=Counter)
    _state: dict[int, _MeterState] = field(default_factory=dict)

    def initialize(self, address: int) -> bool:
        """SND_NKE senden; True, wenn der Zähler mit ACK quittiert."""
        self._state[address] = _MeterState()
        raw = self.bus.transact(ShortFrame(C_SND_NKE, address).encode())
        if raw is None:
            return False
        try:
            return isinstance(decode_frame(raw), AckFrame)
        except MBusError:
            return False

    def poll(self, address: int) -> PollResult:
        state = self._state.setdefault(address, _MeterState())
        last_error = Alarm.NO_RESPONSE
        reading: MeterReading | None = None
        attempts = 0

        for _ in range(self.retries + 1):
            attempts += 1
            self.stats["requests"] += 1
            control = C_REQ_UD2_FCB if state.fcb else C_REQ_UD2
            raw = self.bus.transact(ShortFrame(control, address).encode())
            if raw is None:
                self.stats["timeouts"] += 1
                last_error = Alarm.NO_RESPONSE
                continue
            try:
                frame = decode_frame(raw)
                if (
                    not isinstance(frame, LongFrame)
                    or frame.control != C_RSP_UD
                    or frame.address != address
                ):
                    raise MBusError("unerwartete Antwort")
                reading = self._to_reading(address, frame)
            except ChecksumError:
                self.stats["checksum_errors"] += 1
                last_error = Alarm.CHECKSUM_ERROR
                continue
            except MBusError:
                self.stats["frame_errors"] += 1
                last_error = Alarm.FRAME_ERROR
                continue
            # Erfolgreiche Transaktion: FCB für die nächste Anfrage umschalten.
            # Bei Wiederholungen bleibt das FCB gleich (EN 13757-2).
            state.fcb = not state.fcb
            break

        if reading is None:
            self.stats["failed_polls"] += 1
            return PollResult(address, None, {last_error}, attempts)

        return PollResult(address, reading, self._plausibility(state, reading), attempts)

    def poll_all(self, addresses: list[int]) -> list[PollResult]:
        return [self.poll(a) for a in addresses]

    # ------------------------------------------------------------------ #

    @staticmethod
    def _to_reading(address: int, frame: LongFrame) -> MeterReading:
        header, records = parse_rsp_ud(frame)
        values = {r.quantity: r.value for r in records}
        missing = [q for q in _REQUIRED if q not in values]
        if missing:
            raise MBusError(f"Datensätze fehlen: {missing}")
        return MeterReading(
            address=address,
            serial=header.serial,
            manufacturer=header.manufacturer,
            access_no=header.access_no,
            energy_wh=values["energy"],
            volume_m3=values["volume"],
            power_w=values["power"],
            volume_flow_m3h=values["volume_flow"],
            flow_temp_c=values["flow_temp"],
            return_temp_c=values["return_temp"],
        )

    def _plausibility(self, state: _MeterState, r: MeterReading) -> set[Alarm]:
        alarms: set[Alarm] = set()
        now = self.clock()

        if r.volume_flow_m3h > 0 and r.flow_temp_c + self.temp_hysteresis_k < r.return_temp_c:
            alarms.add(Alarm.SWAPPED_SENSORS)

        if state.last_energy_wh is not None:
            last = state.last_energy_wh
            rollover = last > 0.9 * ENERGY_REGISTER_MAX_WH and r.energy_wh < 0.1 * ENERGY_REGISTER_MAX_WH
            if r.energy_wh < last and not rollover:
                alarms.add(Alarm.COUNTER_REGRESSION)
                self._reset_stall(state)
            elif r.energy_wh == last and r.power_w >= self.min_power_w:
                elapsed_s = max(0.0, now - state.last_poll_s) if state.last_poll_s is not None else 0.0
                state.expected_since_change_wh += r.power_w * elapsed_s / 3600.0
                state.stalled_polls += 1
            else:
                self._reset_stall(state)
        if (
            state.stalled_polls >= self.frozen_after_polls
            and state.expected_since_change_wh >= self.frozen_min_expected_wh
        ):
            alarms.add(Alarm.FROZEN_COUNTER)

        state.last_energy_wh = r.energy_wh
        state.last_poll_s = now
        return alarms

    @staticmethod
    def _reset_stall(state: _MeterState) -> None:
        state.stalled_polls = 0
        state.expected_since_change_wh = 0.0
