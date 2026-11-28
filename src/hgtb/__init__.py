"""heating-gateway-test-bench: simulierter Prüfstand für ein Gebäude-Energie-Gateway."""

from .bus import SimulatedBus
from .clock import SimClock
from .controller import REGISTER_MAP, HeatingControllerSim, Mode
from .faults import FaultInjector, FaultType
from .gateway import Alarm, Gateway, MeterReading, PollResult
from .heat_meter import HeatMeterSim
from .release_gate import DeviceState, FirmwareManifest, Version, evaluate_release

__version__ = "0.3.0"

__all__ = [
    "REGISTER_MAP",
    "Alarm",
    "DeviceState",
    "FaultInjector",
    "FaultType",
    "FirmwareManifest",
    "Gateway",
    "HeatMeterSim",
    "HeatingControllerSim",
    "MeterReading",
    "Mode",
    "PollResult",
    "SimClock",
    "SimulatedBus",
    "Version",
    "evaluate_release",
]
