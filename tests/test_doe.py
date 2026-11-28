"""Versuchsplanung (DOE): vollfaktorielle Pläne statt Einzelfall-Tests.

* Plan A: 2^4 Fehlerfaktoren am Wärmemengenzähler (16 Läufe)
* Plan B: Betriebsart (4) × Tag/Nacht (2) × Außentemperatur (3) am Regler (24 Läufe)

Die erwartete Reaktion kommt aus einem unabhängigen Orakel (Spezifikation),
nicht aus dem Prüfling. Wechselwirkungen werden explizit geprüft.
"""

from itertools import product

import pytest

from hgtb.bus import SimulatedBus
from hgtb.clock import SimClock
from hgtb.controller import HeatingControllerSim, Mode
from hgtb.faults import FaultType
from hgtb.gateway import Alarm, Gateway
from hgtb.heat_meter import HeatMeterSim

FACTORS = (FaultType.NO_RESPONSE, FaultType.BAD_CHECKSUM, FaultType.FROZEN_COUNTER, FaultType.SWAPPED_SENSORS)
PLAN_A = list(product([False, True], repeat=4))


def oracle_meter(no_resp, bad_cs, frozen, swapped):
    """Spezifikation der Alarmprioritäten (siehe FMEA)."""
    if no_resp:
        return {Alarm.NO_RESPONSE}          # Kommunikation maskiert alles andere
    if bad_cs:
        return {Alarm.CHECKSUM_ERROR}
    alarms = set()
    if swapped:
        alarms.add(Alarm.SWAPPED_SENSORS)  # Zähler misst P = 0 -> "eingefroren" nicht erkennbar
    elif frozen:
        alarms.add(Alarm.FROZEN_COUNTER)
    return alarms


@pytest.mark.parametrize("levels", PLAN_A, ids=lambda lv: "".join("+" if x else "-" for x in lv))
def test_doe_full_factorial_meter_faults(levels):
    meter = HeatMeterSim(address=1, serial=1)
    clock = SimClock()
    gw = Gateway(SimulatedBus([meter]), clock=clock)
    for _ in range(2):  # fehlerfreier Vorlauf: Basiswert für Plausibilität
        clock.advance(600)
        meter.advance(600)
        assert gw.poll(1).ok
    for fault, on in zip(FACTORS, levels, strict=True):
        if on:
            meter.faults.inject(fault)
    alarms = set()
    for _ in range(gw.frozen_after_polls):
        clock.advance(600)
        meter.advance(600)
        alarms = gw.poll(1).alarms
    assert alarms == oracle_meter(*levels)


def test_doe_interaction_swapped_masks_frozen():
    """Wechselwirkung aus Plan A: vertauschte Fühler verdecken ein eingefrorenes Zählwerk.

    Nach Beheben des Fühlerfehlers muss der eingefrorene Zähler sichtbar werden.
    """
    meter = HeatMeterSim(address=1, serial=1)
    clock = SimClock()
    gw = Gateway(SimulatedBus([meter]), clock=clock)
    meter.faults.inject(FaultType.FROZEN_COUNTER)
    meter.faults.inject(FaultType.SWAPPED_SENSORS)
    for _ in range(4):
        clock.advance(600)
        meter.advance(600)
        assert gw.poll(1).alarms == {Alarm.SWAPPED_SENSORS}
    meter.faults.clear(FaultType.SWAPPED_SENSORS)
    seen = set()
    for _ in range(gw.frozen_after_polls + 1):
        clock.advance(600)
        meter.advance(600)
        seen |= gw.poll(1).alarms
    assert Alarm.FROZEN_COUNTER in seen


PLAN_B = list(product(list(Mode), [True, False], [-10.0, 10.0, 25.0]))


def oracle_pump(mode, day, outdoor):
    if mode == Mode.OFF:
        room = 5.0 if outdoor < 3.0 else None
    elif mode == Mode.COMFORT or (mode == Mode.AUTO and day):
        room = 21.0
    else:
        room = 17.0
    return room is not None and outdoor < room - 1.0


@pytest.mark.parametrize("mode, day, outdoor", PLAN_B,
                         ids=[f"{m.name}-{'Tag' if d else 'Nacht'}-{o:+.0f}C" for m, d, o in PLAN_B])
def test_doe_controller_mode_schedule_weather(mode, day, outdoor):
    ctrl = HeatingControllerSim()
    ctrl.write("mode", mode)
    ctrl.daytime = day
    ctrl.outdoor_temp_c = outdoor
    expected = oracle_pump(mode, day, outdoor)
    assert ctrl.pump_on() is expected
    assert ctrl.read("pump_state") == (1 if expected else 0)
    if expected:
        assert ctrl.read("flow_setpoint") <= ctrl.read("max_flow_temp")
