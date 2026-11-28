import pytest

from hgtb.controller import (
    REGISTER_MAP,
    HeatingControllerSim,
    IllegalDataAddress,
    IllegalDataValue,
    Mode,
    ReadOnlyRegister,
)


def test_register_map_is_unique_and_readable():
    addresses = [r.address for r in REGISTER_MAP]
    assert len(addresses) == len(set(addresses))
    ctrl = HeatingControllerSim()
    ctrl.outdoor_temp_c = -12.3
    words = ctrl.read_holding_registers(0, 6)
    assert len(words) == 6
    assert ctrl.read("outdoor_temp") == pytest.approx(-12.3)
    assert words[0] == (-123) & 0xFFFF  # Zweierkomplement


def test_write_writable_register():
    ctrl = HeatingControllerSim()
    ctrl.write("comfort_setpoint", 22.5)
    assert ctrl.read("comfort_setpoint") == pytest.approx(22.5)
    ctrl.write_register(100, int(Mode.ECO))
    assert ctrl.mode == Mode.ECO


def test_write_read_only_register_is_rejected():
    ctrl = HeatingControllerSim()
    with pytest.raises(ReadOnlyRegister) as exc:
        ctrl.write_register(1, 500)
    assert exc.value.code == 0x02


def test_write_out_of_range_is_rejected_and_value_kept():
    ctrl = HeatingControllerSim()
    with pytest.raises(IllegalDataValue) as exc:
        ctrl.write("max_flow_temp", 95.0)
    assert exc.value.code == 0x03
    with pytest.raises(IllegalDataValue):
        ctrl.write_register(100, 7)
    assert ctrl.read("max_flow_temp") == pytest.approx(75.0)


def test_illegal_address_is_rejected():
    ctrl = HeatingControllerSim()
    with pytest.raises(IllegalDataAddress):
        ctrl.read_holding_registers(4, 4)  # Lücke zwischen 5 und 100
    with pytest.raises(IllegalDataAddress):
        ctrl.write_register(999, 1)


def test_heating_curve_limits_and_modes():
    ctrl = HeatingControllerSim()  # Auto/Tag: 21 °C, Steilheit 1,2
    ctrl.outdoor_temp_c = 0.0
    assert ctrl.flow_setpoint() == pytest.approx(21 + 1.2 * 21)
    ctrl.outdoor_temp_c = -30.0
    assert ctrl.flow_setpoint() == pytest.approx(75.0)  # auf Max. begrenzt
    ctrl.outdoor_temp_c = 20.5
    assert ctrl.flow_setpoint() == 0.0 and not ctrl.pump_on()  # Heizgrenze
    ctrl.write("mode", Mode.OFF)
    ctrl.outdoor_temp_c = 10.0
    assert not ctrl.pump_on()
    ctrl.outdoor_temp_c = -5.0
    assert ctrl.pump_on()  # Frostschutz trotz "Aus"
    assert ctrl.read("pump_state") == 1
