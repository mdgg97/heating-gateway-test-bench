"""Demo-Szenario: drei Zähler am Bus, je ein Fehler, eine Stunde Betrieb.

Aufruf: ``hgtb-bench`` oder ``python -m hgtb.bench``
"""

from __future__ import annotations

from .bus import SimulatedBus
from .clock import SimClock
from .faults import FaultType
from .gateway import Gateway
from .heat_meter import HeatMeterSim


def run(polls: int = 6, interval_s: float = 600.0) -> list[str]:
    meters = [
        HeatMeterSim(address=1, serial=10000001),
        HeatMeterSim(address=2, serial=10000002, flow_lph=350.0),
        HeatMeterSim(address=3, serial=10000003, flow_temp_c=60.0, return_temp_c=45.0),
        HeatMeterSim(address=4, serial=10000004),
    ]
    meters[1].faults.inject(FaultType.FROZEN_COUNTER)
    meters[2].faults.inject(FaultType.SWAPPED_SENSORS)
    meters[3].faults.inject(FaultType.BAD_CHECKSUM, count=1)

    bus = SimulatedBus(list(meters))
    clock = SimClock()
    gw = Gateway(bus, clock=clock)
    for m in meters:
        gw.initialize(m.address)
    lines = []
    for n in range(polls):
        clock.advance(interval_s)
        for m in meters:
            m.advance(interval_s)
        for res in gw.poll_all([m.address for m in meters]):
            r = res.reading
            values = (
                f"E={r.energy_wh:>8.0f} Wh  P={r.power_w:>6.0f} W  "
                f"VL={r.flow_temp_c:4.1f} RL={r.return_temp_c:4.1f}"
                if r
                else "keine Daten"
            )
            alarms = ",".join(sorted(a.value for a in res.alarms)) or "-"
            lines.append(
                f"t={n + 1:02d} addr={res.address}  {values}  Versuche={res.attempts}  Alarme={alarms}"
            )
    lines.append(f"Statistik: {dict(gw.stats)}")
    return lines


def main() -> int:
    for line in run():
        print(line)
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
