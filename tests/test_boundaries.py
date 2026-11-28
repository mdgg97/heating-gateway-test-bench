"""Grenzwertanalyse und Äquivalenzklassen (BVA/EP).

Für jede Grenze werden der Grenzwert selbst und der nächste Wert außerhalb
(± 1 LSB bzw. ± 1 Auflösungsschritt) geprüft.
"""

import pytest

from hgtb.bus import SimulatedBus
from hgtb.controller import REGISTER_MAP, HeatingControllerSim, IllegalDataValue, ModbusException, Mode
from hgtb.faults import FaultType
from hgtb.gateway import Alarm, Gateway
from hgtb.heat_meter import HeatMeterSim
from hgtb.mbus import (
    C_RSP_UD,
    CI_RSP_VARIABLE,
    FrameError,
    LongFrame,
    bcd_to_int,
    decode_frame,
    decode_records,
    encode_record,
    int_to_bcd,
)

WRITABLE = [r for r in REGISTER_MAP if r.writable]


# -- Registergrenzen: min, max, min - 1 LSB, max + 1 LSB ------------------- #


@pytest.mark.parametrize("reg", WRITABLE, ids=lambda r: r.name)
@pytest.mark.parametrize("edge", ["min", "max"])
def test_register_limits_accept_boundary(reg, edge):
    ctrl = HeatingControllerSim()
    value = reg.minimum if edge == "min" else reg.maximum
    ctrl.write(reg.name, value)
    assert ctrl.read(reg.name) == pytest.approx(value)


@pytest.mark.parametrize("reg", WRITABLE, ids=lambda r: r.name)
@pytest.mark.parametrize("edge", ["below_min", "above_max"])
def test_register_limits_reject_one_lsb_outside(reg, edge):
    ctrl = HeatingControllerSim()
    before = ctrl.read(reg.name)
    value = reg.minimum - reg.scale if edge == "below_min" else reg.maximum + reg.scale
    with pytest.raises(IllegalDataValue):
        ctrl.write(reg.name, value)
    assert ctrl.read(reg.name) == pytest.approx(before)


@pytest.mark.parametrize("word", [-1, 0x10000])
def test_register_word_outside_16_bit_rejected(word):
    with pytest.raises(IllegalDataValue):
        HeatingControllerSim().write_register(101, word)


@pytest.mark.parametrize("count, ok", [(0, False), (1, True), (6, True), (7, False), (126, False)])
def test_read_count_boundaries(count, ok):
    ctrl = HeatingControllerSim()
    if ok:
        assert len(ctrl.read_holding_registers(0, count)) == count
    else:
        with pytest.raises(ModbusException):  # 0x02 oder 0x03
            ctrl.read_holding_registers(0, count)


# -- M-Bus-Rahmen ------------------------------------------------------------ #


@pytest.mark.parametrize("data_len, ok", [(0, True), (252, True), (253, False)])
def test_long_frame_length_boundaries(data_len, ok):
    frame = LongFrame(C_RSP_UD, 1, CI_RSP_VARIABLE, bytes(data_len))
    if ok:
        raw = frame.encode()
        assert raw[1] == data_len + 3 and decode_frame(raw) == frame
    else:
        with pytest.raises(FrameError):
            frame.encode()


@pytest.mark.parametrize("l_field, ok", [(2, False), (3, True)])
def test_minimum_l_field(l_field, ok):
    body = bytes([C_RSP_UD, 1, CI_RSP_VARIABLE])[:l_field]
    raw = bytes([0x68, l_field, l_field, 0x68]) + body + bytes([sum(body) & 0xFF, 0x16])
    if ok:
        assert decode_frame(raw) == LongFrame(C_RSP_UD, 1, CI_RSP_VARIABLE)
    else:
        with pytest.raises(FrameError):
            decode_frame(raw)


@pytest.mark.parametrize("value, ok", [(-1, False), (0, True), (99_999_999, True), (100_000_000, False)])
def test_bcd8_boundaries(value, ok):
    if ok:
        assert bcd_to_int(int_to_bcd(value, 4)) == value
    else:
        with pytest.raises(ValueError):
            int_to_bcd(value, 4)


@pytest.mark.parametrize(
    "dif, value, ok",
    [
        (0x01, -128, True), (0x01, 127, True), (0x01, 128, False),
        (0x02, -32768, True), (0x02, 32767, True), (0x02, 32768, False),
        (0x04, -(2**31), True), (0x04, 2**31 - 1, True), (0x04, 2**31, False),
    ],
)
def test_signed_integer_record_boundaries(dif, value, ok):
    if ok:
        (record,) = decode_records(encode_record(dif, 0x5B, value))  # VIF 0x5B: 1 °C
        assert record.value == value
    else:
        with pytest.raises(OverflowError):
            encode_record(dif, 0x5B, value)


# -- Gateway-Schwellen ------------------------------------------------------- #


@pytest.mark.parametrize("return_temp, alarm", [(50.5, False), (50.6, True)])
def test_swapped_sensor_hysteresis_boundary(return_temp, alarm):
    # VL 50,0 °C, Hysterese 0,5 K: genau auf der Grenze kein Alarm
    meter = HeatMeterSim(address=1, serial=1, flow_temp_c=50.0, return_temp_c=return_temp)
    result = Gateway(SimulatedBus([meter])).poll(1)
    assert (Alarm.SWAPPED_SENSORS in result.alarms) is alarm


@pytest.mark.parametrize("retries", [0, 1, 2, 3])
def test_retry_count_boundaries(retries):
    meter = HeatMeterSim(address=1, serial=1)
    meter.faults.inject(FaultType.NO_RESPONSE)
    result = Gateway(SimulatedBus([meter]), retries=retries).poll(1)
    assert result.attempts == retries + 1 and result.alarms == {Alarm.NO_RESPONSE}


@pytest.mark.parametrize("failures, recovered", [(2, True), (3, False)])
def test_transient_fault_vs_retry_budget(failures, recovered):
    # Standard: 1 + 2 Wiederholungen -> 2 gestörte Antworten werden überbrückt, 3 nicht
    meter = HeatMeterSim(address=1, serial=1)
    meter.faults.inject(FaultType.NO_RESPONSE, count=failures)
    assert Gateway(SimulatedBus([meter])).poll(1).ok is recovered


# -- Regler: Heizgrenze und Frostschutz ------------------------------------- #


@pytest.mark.parametrize("outdoor, pump", [(19.9, True), (20.0, False)])
def test_heating_limit_boundary(outdoor, pump):
    ctrl = HeatingControllerSim()  # Komfort 21 °C, Heizgrenze 1 K -> 20 °C
    ctrl.outdoor_temp_c = outdoor
    assert ctrl.pump_on() is pump


@pytest.mark.parametrize("outdoor, pump", [(2.9, True), (3.0, False)])
def test_frost_protection_boundary(outdoor, pump):
    ctrl = HeatingControllerSim()
    ctrl.write("mode", Mode.OFF)
    ctrl.outdoor_temp_c = outdoor
    assert ctrl.pump_on() is pump


@pytest.mark.parametrize(
    "raw",
    [
        bytes([0x10, 0x5B, 0x01, 0x5C, 0x00]),        # falsches Stoppzeichen
        bytes([0x10, 0x5B, 0x01, 0x5C]),              # 4 Bytes
        bytes([0x10, 0x5B, 0x01, 0x5C, 0x16, 0x16]),  # 6 Bytes
    ],
    ids=["stopp", "zu_kurz", "zu_lang"],
)
def test_short_frame_structure_errors(raw):
    """Gefunden per Mutationstest: Stoppzeichen-Prüfung im Kurzrahmen war ungetestet."""
    with pytest.raises(FrameError):
        decode_frame(raw)
