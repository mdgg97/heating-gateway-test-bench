"""Simulator für einen M-Bus-Wärmemengenzähler.

Physik: P = V̇ · ρ · c_p · (T_VL - T_RL). Der Zähler misst die Temperaturen über
seine Fühler; sind die Fühler vertauscht, sieht er eine negative Spreizung,
zählt keine Energie mehr und meldet Leistung 0 (wie ein reales Gerät).

Link-Layer-Verhalten nach EN 13757-2: Kommt REQ_UD2 mit demselben FCB wie die
vorige Anfrage (Wiederholung durch den Master), sendet der Zähler die letzte
Antwort unverändert erneut, statt neue Daten zu erzeugen. SND_NKE setzt das
FCB-Gedächtnis zurück.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .faults import FaultInjector, FaultType
from .mbus import (
    ACK,
    ADDR_BROADCAST_REPLY,
    C_REQ_UD2,
    C_REQ_UD2_FCB,
    C_SND_NKE,
    MEDIUM_HEAT_OUTLET,
    FixedHeader,
    MBusError,
    ShortFrame,
    build_rsp_ud,
    decode_frame,
    encode_record,
)

CP_WATER = 4186.0  # J/(kg·K)
RHO_WATER = 1.0    # kg/l (vereinfachend)
ENERGY_ROLLOVER_WH = 10**8  # 8 BCD-Stellen: Zählwerk läuft nach 99 999 999 Wh auf 0 über
FCB_BIT = 0x20


@dataclass
class HeatMeterSim:
    address: int
    serial: int
    manufacturer: str = "HGT"
    version: int = 1
    flow_temp_c: float = 70.0
    return_temp_c: float = 50.0
    flow_lph: float = 500.0
    energy_wh: float = 0.0
    volume_l: float = 0.0
    access_no: int = 0
    faults: FaultInjector = field(default_factory=FaultInjector)
    _last_fcb: bool | None = field(default=None, init=False, repr=False)
    _last_response: bytes | None = field(default=None, init=False, repr=False)

    # -- Messwerte aus Sicht des Zählers ------------------------------------ #

    def measured_temps(self) -> tuple[float, float]:
        if self.faults.is_active(FaultType.SWAPPED_SENSORS):
            return self.return_temp_c, self.flow_temp_c
        return self.flow_temp_c, self.return_temp_c

    def power_w(self) -> float:
        t_flow, t_return = self.measured_temps()
        spread = t_flow - t_return
        if spread <= 0 or self.flow_lph <= 0:
            return 0.0
        mass_flow_kg_s = self.flow_lph * RHO_WATER / 3600.0
        return mass_flow_kg_s * CP_WATER * spread

    def advance(self, seconds: float) -> None:
        """Simulationszeit fortschreiben und Zählwerke integrieren."""
        if seconds < 0:
            raise ValueError("Zeit läuft nicht rückwärts")
        # Rückwärtsfluss zählt nicht (Volumenzählwerk läuft nicht rückwärts)
        self.volume_l += max(0.0, self.flow_lph) * seconds / 3600.0
        if not self.faults.is_active(FaultType.FROZEN_COUNTER):
            self.energy_wh += self.power_w() * seconds / 3600.0

    # -- Busprotokoll ------------------------------------------------------- #

    def handle(self, raw: bytes) -> bytes | None:
        try:
            frame = decode_frame(raw)
        except MBusError:
            return None  # Slaves antworten nicht auf gestörte Rahmen
        if not isinstance(frame, ShortFrame):
            return None
        if frame.address not in (self.address, ADDR_BROADCAST_REPLY):
            return None
        if self.faults.trigger(FaultType.NO_RESPONSE):
            return None

        if frame.control == C_SND_NKE:
            self._last_fcb = None
            self._last_response = None
            return bytes([ACK])
        if frame.control in (C_REQ_UD2, C_REQ_UD2_FCB):
            fcb = bool(frame.control & FCB_BIT)
            if fcb == self._last_fcb and self._last_response is not None:
                response = self._last_response  # Wiederholung: gleiche Antwort
            else:
                response = self._rsp_ud()
                self._last_fcb, self._last_response = fcb, response
            if self.faults.trigger(FaultType.BAD_CHECKSUM):
                response = response[:-2] + bytes([(response[-2] + 1) & 0xFF]) + response[-1:]
            return response
        return None

    def _rsp_ud(self) -> bytes:
        self.access_no = (self.access_no + 1) & 0xFF
        t_flow, t_return = self.measured_temps()
        header = FixedHeader(
            serial=self.serial,
            manufacturer=self.manufacturer,
            version=self.version,
            medium=MEDIUM_HEAT_OUTLET,
            access_no=self.access_no,
        )
        records = b"".join(
            [
                encode_record(0x0C, 0x03, int(self.energy_wh) % ENERGY_ROLLOVER_WH),  # Energie, Wh, BCD8
                encode_record(0x04, 0x13, round(self.volume_l)),    # Volumen, l
                encode_record(0x04, 0x2B, round(self.power_w())),   # Leistung, W
                encode_record(0x04, 0x3B, round(self.flow_lph)),    # Durchfluss, l/h
                encode_record(0x02, 0x5A, round(t_flow * 10)),      # Vorlauf, 0,1 °C
                encode_record(0x02, 0x5E, round(t_return * 10)),    # Rücklauf, 0,1 °C
            ]
        )
        return build_rsp_ud(self.address, header, records).encode()
