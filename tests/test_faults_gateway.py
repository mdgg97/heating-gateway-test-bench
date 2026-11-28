import pytest

from hgtb.bus import SimulatedBus
from hgtb.clock import SimClock
from hgtb.controller import ERROR_SENSOR_PLAUSIBILITY, DeviceTimeout, HeatingControllerSim
from hgtb.faults import FaultType
from hgtb.gateway import Alarm, Gateway
from hgtb.heat_meter import HeatMeterSim
from hgtb.mbus import C_REQ_UD2, C_REQ_UD2_FCB, decode_frame


@pytest.fixture
def bench():
    meter = HeatMeterSim(address=1, serial=11112222)
    bus = SimulatedBus([meter])
    return meter, bus, Gateway(bus, clock=SimClock())


def tick(gw, meter, seconds):
    """Simulationszeit für Gateway-Uhr und Zähler gemeinsam fortschreiben."""
    gw.clock.advance(seconds)
    meter.advance(seconds)


def test_healthy_meter_polls_without_alarms_and_toggles_fcb(bench):
    meter, bus, gw = bench
    assert gw.initialize(1)
    tick(gw, meter, 600)
    first = gw.poll(1)
    tick(gw, meter, 600)
    second = gw.poll(1)
    assert first.ok and second.ok and first.attempts == 1
    assert second.reading.energy_wh > first.reading.energy_wh
    controls = [decode_frame(req).control for req, _ in bus.log[1:]]
    assert controls == [C_REQ_UD2, C_REQ_UD2_FCB]
    # Regression: Überlauf des 8-stelligen Zählwerks ist kein Rücklauf
    meter.energy_wh = 99_999_000.0
    tick(gw, meter, 0)
    assert gw.poll(1).ok
    tick(gw, meter, 600)
    wrapped = gw.poll(1)
    assert wrapped.ok and wrapped.reading.energy_wh < 1000


def test_no_response_retries_then_raises_alarm(bench):
    meter, _bus, gw = bench
    meter.faults.inject(FaultType.NO_RESPONSE)
    result = gw.poll(1)
    assert result.reading is None
    assert result.alarms == {Alarm.NO_RESPONSE}
    assert result.attempts == gw.retries + 1 == 3
    assert gw.stats["timeouts"] == 3
    # Regression: Adresskonflikt -> überlagerte Antworten -> gestörter Rahmen
    twins = SimulatedBus([HeatMeterSim(address=5, serial=1), HeatMeterSim(address=5, serial=2)])
    collided = Gateway(twins).poll(5)
    assert collided.reading is None
    assert collided.alarms <= {Alarm.CHECKSUM_ERROR, Alarm.FRAME_ERROR} and collided.alarms


def test_single_bad_checksum_is_recovered_by_retry(bench):
    meter, bus, gw = bench
    meter.faults.inject(FaultType.BAD_CHECKSUM, count=1)
    result = gw.poll(1)
    assert result.ok and result.attempts == 2
    assert gw.stats["checksum_errors"] == 1
    # Wiederholung mit unverändertem FCB (EN 13757-2)
    assert decode_frame(bus.log[0][0]).control == decode_frame(bus.log[1][0]).control
    # Regression: Zähler wiederholt dieselbe Antwort (gleiche Zugriffsnummer)
    assert result.reading.access_no == 1 and meter.access_no == 1


def test_persistent_bad_checksum_raises_alarm(bench):
    meter, _bus, gw = bench
    meter.faults.inject(FaultType.BAD_CHECKSUM)
    result = gw.poll(1)
    assert result.reading is None and result.alarms == {Alarm.CHECKSUM_ERROR}
    meter.faults.clear()
    assert gw.poll(1).ok  # Gateway erholt sich nach Fehlerbeseitigung


def test_frozen_counter_detected_after_configured_polls(bench):
    meter, _bus, gw = bench
    tick(gw, meter, 600)
    assert gw.poll(1).ok
    meter.faults.inject(FaultType.FROZEN_COUNTER)
    alarms = []
    for _ in range(gw.frozen_after_polls):
        tick(gw, meter, 600)
        alarms.append(gw.poll(1).alarms)
    assert alarms[:-1] == [set()] * (gw.frozen_after_polls - 1)
    assert Alarm.FROZEN_COUNTER in alarms[-1]
    meter.faults.clear()
    tick(gw, meter, 600)
    assert gw.poll(1).ok
    # Regression: kleine Last + kurzes Intervall -> Zählwerk (1 Wh) ändert sich
    # nicht bei jeder Abfrage; das darf keinen Fehlalarm auslösen.
    slow = HeatMeterSim(address=2, serial=2, flow_lph=20, flow_temp_c=30, return_temp_c=25)
    gw2 = Gateway(SimulatedBus([slow]), clock=SimClock())
    seen = set()
    for _ in range(20):
        tick(gw2, slow, 2)
        seen |= gw2.poll(2).alarms
    assert slow.power_w() > gw2.min_power_w and not seen


def test_swapped_sensors_on_meter_detected(bench):
    meter, _bus, gw = bench
    meter.faults.inject(FaultType.SWAPPED_SENSORS)
    tick(gw, meter, 600)
    result = gw.poll(1)
    assert Alarm.SWAPPED_SENSORS in result.alarms
    assert result.reading.flow_temp_c < result.reading.return_temp_c
    assert result.reading.power_w == 0  # Zähler sieht negative Spreizung
    assert Alarm.FROZEN_COUNTER not in result.alarms


def test_controller_faults_swapped_sensors_and_timeout():
    ctrl = HeatingControllerSim()
    ctrl.outdoor_temp_c = -5.0
    ctrl.faults.inject(FaultType.SWAPPED_SENSORS)
    assert ctrl.read("flow_temp") < ctrl.read("return_temp")
    assert ctrl.read("error_code") == ERROR_SENSOR_PLAUSIBILITY
    ctrl.faults.inject(FaultType.NO_RESPONSE, count=1)
    with pytest.raises(DeviceTimeout):
        ctrl.read("outdoor_temp")
    assert ctrl.read("outdoor_temp") == pytest.approx(-5.0)
