"""Simulierter M-Bus: verbindet Master (Gateway) und Slaves (Zähler)."""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Protocol


class BusDevice(Protocol):
    def handle(self, raw: bytes) -> bytes | None: ...


@dataclass
class SimulatedBus:
    devices: list[BusDevice] = field(default_factory=list)
    log: list[tuple[bytes, bytes | None]] = field(default_factory=list)

    def attach(self, device: BusDevice) -> None:
        self.devices.append(device)

    def transact(self, request: bytes) -> bytes | None:
        """Sendet einen Rahmen und liefert die Antwort oder None (Timeout).

        Antworten mehrere Slaves gleichzeitig (Adresskonflikt), überlagern sich
        ihre Stromsignale. Auf dem M-Bus ist "Space" (logisch 0, höherer Strom)
        dominant, die Bits verknüpfen sich also UND-artig. Der Master empfängt
        einen verfälschten Rahmen und muss ihn als Rahmen-/Prüfsummenfehler
        verwerfen.
        """
        responses = [r for d in self.devices if (r := d.handle(request)) is not None]
        if not responses:
            response = None
        elif len(responses) == 1:
            response = responses[0]
        else:
            response = self._collide(responses)
        self.log.append((request, response))
        return response

    @staticmethod
    def _collide(responses: list[bytes]) -> bytes:
        length = max(len(r) for r in responses)
        padded = [r.ljust(length, b"\xff") for r in responses]  # Ruhepegel "Mark" = 1
        out = bytearray(padded[0])
        for other in padded[1:]:
            for i, byte in enumerate(other):
                out[i] &= byte
        return bytes(out)


@dataclass
class NoisyBus(SimulatedBus):
    """Bus mit zufälligen Übertragungsfehlern (für statistische Tests / Dauerlauf).

    Jede Antwort wird mit Wahrscheinlichkeit ``frame_error_rate`` in genau
    einem Bit verfälscht; mit ``loss_rate`` geht sie ganz verloren.
    """

    frame_error_rate: float = 0.0
    loss_rate: float = 0.0
    seed: int = 0

    def __post_init__(self) -> None:
        if not (0.0 <= self.frame_error_rate <= 1.0 and 0.0 <= self.loss_rate <= 1.0):
            raise ValueError("Raten müssen zwischen 0 und 1 liegen")
        self._rng = random.Random(self.seed)

    def transact(self, request: bytes) -> bytes | None:
        response = super().transact(request)
        if response is None:
            return None
        if self._rng.random() < self.loss_rate:
            return None
        if self._rng.random() < self.frame_error_rate:
            corrupted = bytearray(response)
            pos = self._rng.randrange(len(corrupted))
            corrupted[pos] ^= 1 << self._rng.randrange(8)
            return bytes(corrupted)
        return response
