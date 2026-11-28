"""Fehlerinjektion für die Simulatoren.

Ein Fehler ist entweder dauerhaft aktiv (``count=None``) oder wirkt nur auf die
nächsten ``count`` Antworten, z. B. um einen einzelnen gestörten Rahmen zu
simulieren, den das Gateway per Wiederholung abfangen soll.
"""

from __future__ import annotations

from enum import Enum


class FaultType(str, Enum):
    NO_RESPONSE = "no_response"          # Gerät antwortet nicht (Timeout)
    BAD_CHECKSUM = "bad_checksum"        # Antwort mit falscher Prüfsumme
    FROZEN_COUNTER = "frozen_counter"    # Energiezählwerk bleibt stehen
    SWAPPED_SENSORS = "swapped_sensors"  # Vor- und Rücklauffühler vertauscht


class FaultInjector:
    def __init__(self) -> None:
        self._active: dict[FaultType, int | None] = {}

    def inject(self, fault: FaultType, count: int | None = None) -> None:
        if count is not None and count < 1:
            raise ValueError("count muss >= 1 oder None sein")
        self._active[FaultType(fault)] = count

    def clear(self, fault: FaultType | None = None) -> None:
        if fault is None:
            self._active.clear()
        else:
            self._active.pop(FaultType(fault), None)

    def is_active(self, fault: FaultType) -> bool:
        return fault in self._active

    def trigger(self, fault: FaultType) -> bool:
        """Prüft, ob der Fehler jetzt wirkt, und zählt begrenzte Fehler herunter."""
        if fault not in self._active:
            return False
        remaining = self._active[fault]
        if remaining is not None:
            if remaining <= 1:
                del self._active[fault]
            else:
                self._active[fault] = remaining - 1
        return True

    @property
    def active(self) -> frozenset[FaultType]:
        return frozenset(self._active)
