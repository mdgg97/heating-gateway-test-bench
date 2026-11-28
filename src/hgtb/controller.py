"""Simulator für einen Heizungsregler mit Modbus-artiger Registermap.

Register sind 16-Bit-Worte (vorzeichenbehaftet, Zweierkomplement) mit festem
Skalierungsfaktor. Fehler werden wie Modbus-Ausnahmen gemeldet.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum

from .faults import FaultInjector, FaultType


class ModbusException(Exception):
    code = 0x00


class IllegalDataAddress(ModbusException):
    code = 0x02


class ReadOnlyRegister(IllegalDataAddress):
    """Schreibzugriff auf ein Nur-Lese-Register (gemeldet als 0x02)."""


class IllegalDataValue(ModbusException):
    code = 0x03


class DeviceTimeout(TimeoutError):
    pass


class Mode(IntEnum):
    OFF = 0
    AUTO = 1
    COMFORT = 2
    ECO = 3


ERROR_NONE = 0
ERROR_SENSOR_PLAUSIBILITY = 17  # Vorlauf < Rücklauf bei laufender Pumpe


@dataclass(frozen=True)
class Register:
    address: int
    name: str
    unit: str
    scale: float
    writable: bool
    minimum: float
    maximum: float
    description: str = ""

    def to_raw(self, value: float) -> int:
        raw = round(value / self.scale)
        if not -32768 <= raw <= 32767:
            raise IllegalDataValue(f"{self.name}: {value} nicht als int16 darstellbar")
        return raw & 0xFFFF

    def from_raw(self, word: int) -> float:
        signed = word - 0x10000 if word & 0x8000 else word
        return round(signed * self.scale, 6)


REGISTER_MAP: tuple[Register, ...] = (
    Register(0, "outdoor_temp", "°C", 0.1, False, -50, 60, "Außentemperatur"),
    Register(1, "flow_temp", "°C", 0.1, False, 0, 120, "Vorlauftemperatur Ist"),
    Register(2, "return_temp", "°C", 0.1, False, 0, 120, "Rücklauftemperatur Ist"),
    Register(3, "flow_setpoint", "°C", 0.1, False, 0, 120, "Vorlauf-Sollwert (Heizkurve)"),
    Register(4, "pump_state", "", 1, False, 0, 1, "Heizkreispumpe 0=aus 1=ein"),
    Register(5, "error_code", "", 1, False, 0, 999, "Fehlercode, 0 = kein Fehler"),
    Register(100, "mode", "", 1, True, 0, 3, "Betriebsart 0=Aus 1=Auto 2=Komfort 3=Eco"),
    Register(101, "comfort_setpoint", "°C", 0.1, True, 15, 28, "Raumsollwert Komfort"),
    Register(102, "eco_setpoint", "°C", 0.1, True, 10, 22, "Raumsollwert Eco"),
    Register(103, "curve_slope", "", 0.01, True, 0.2, 3.5, "Heizkurvensteilheit"),
    Register(104, "max_flow_temp", "°C", 0.1, True, 30, 90, "Max. Vorlauftemperatur"),
    Register(105, "flow_offset", "K", 0.1, True, -10, 10, "Versatz auf Heizkurve (z. B. vom RL-Agent)"),
)

_BY_ADDRESS = {r.address: r for r in REGISTER_MAP}
_BY_NAME = {r.name: r for r in REGISTER_MAP}

FROST_PROTECTION_OUTDOOR_C = 3.0
FROST_PROTECTION_ROOM_C = 5.0
HEATING_LIMIT_K = 1.0  # Heizgrenze: Außentemperatur >= Raumsoll - 1 K -> keine Wärmeanforderung


class HeatingControllerSim:
    def __init__(self, unit_id: int = 1) -> None:
        self.unit_id = unit_id
        self.faults = FaultInjector()
        self.outdoor_temp_c = 5.0
        self.flow_temp_c = 45.0
        self.return_temp_c = 35.0
        self.daytime = True  # Auto-Modus: Tag = Komfort, Nacht = Eco
        self._params: dict[str, float] = {
            "mode": float(Mode.AUTO),
            "comfort_setpoint": 21.0,
            "eco_setpoint": 17.0,
            "curve_slope": 1.2,
            "max_flow_temp": 75.0,
            "flow_offset": 0.0,
        }

    # -- Regelung ----------------------------------------------------------- #

    @property
    def mode(self) -> Mode:
        return Mode(int(self._params["mode"]))

    def room_setpoint(self) -> float | None:
        mode = self.mode
        if mode == Mode.OFF:
            if self.outdoor_temp_c < FROST_PROTECTION_OUTDOOR_C:
                return FROST_PROTECTION_ROOM_C
            return None
        if mode == Mode.COMFORT or (mode == Mode.AUTO and self.daytime):
            return self._params["comfort_setpoint"]
        return self._params["eco_setpoint"]

    def flow_setpoint(self) -> float:
        room = self.room_setpoint()
        if room is None or self.outdoor_temp_c >= room - HEATING_LIMIT_K:
            return 0.0
        slope = self._params["curve_slope"]
        setpoint = room + slope * (room - self.outdoor_temp_c) + self._params["flow_offset"]
        return round(min(max(setpoint, room), self._params["max_flow_temp"]), 1)

    def pump_on(self) -> bool:
        return self.flow_setpoint() > 0

    def measured_temps(self) -> tuple[float, float]:
        if self.faults.is_active(FaultType.SWAPPED_SENSORS):
            return self.return_temp_c, self.flow_temp_c
        return self.flow_temp_c, self.return_temp_c

    def error_code(self) -> int:
        flow, ret = self.measured_temps()
        if self.pump_on() and flow < ret:
            return ERROR_SENSOR_PLAUSIBILITY
        return ERROR_NONE

    def _value(self, name: str) -> float:
        flow, ret = self.measured_temps()
        live = {
            "outdoor_temp": self.outdoor_temp_c,
            "flow_temp": flow,
            "return_temp": ret,
            "flow_setpoint": self.flow_setpoint(),
            "pump_state": 1.0 if self.pump_on() else 0.0,
            "error_code": float(self.error_code()),
        }
        return live[name] if name in live else self._params[name]

    # -- Registerzugriff ---------------------------------------------------- #

    def _check_link(self) -> None:
        if self.faults.trigger(FaultType.NO_RESPONSE):
            raise DeviceTimeout(f"Regler {self.unit_id} antwortet nicht")

    def read_holding_registers(self, start: int, count: int) -> list[int]:
        self._check_link()
        if not 1 <= count <= 125:
            raise IllegalDataValue("Anzahl muss 1..125 sein")
        words = []
        for address in range(start, start + count):
            reg = _BY_ADDRESS.get(address)
            if reg is None:
                raise IllegalDataAddress(f"Register {address} existiert nicht")
            words.append(reg.to_raw(self._value(reg.name)))
        return words

    def write_register(self, address: int, word: int) -> None:
        self._check_link()
        reg = _BY_ADDRESS.get(address)
        if reg is None:
            raise IllegalDataAddress(f"Register {address} existiert nicht")
        if not reg.writable:
            raise ReadOnlyRegister(f"Register {address} ({reg.name}) ist nur lesbar")
        if not 0 <= word <= 0xFFFF:
            raise IllegalDataValue("Wert ist kein 16-Bit-Wort")
        value = reg.from_raw(word)
        if not reg.minimum <= value <= reg.maximum:
            raise IllegalDataValue(
                f"{reg.name}={value} außerhalb [{reg.minimum}, {reg.maximum}]"
            )
        self._params[reg.name] = value

    # -- Komfort-API in physikalischen Einheiten ---------------------------- #

    def read(self, name: str) -> float:
        reg = _BY_NAME[name]
        return reg.from_raw(self.read_holding_registers(reg.address, 1)[0])

    def write(self, name: str, value: float) -> None:
        reg = _BY_NAME[name]
        self.write_register(reg.address, reg.to_raw(value))
