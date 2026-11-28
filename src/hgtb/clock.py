"""Simulationsuhr: gemeinsame Zeitbasis für Gateway und Simulatoren."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class SimClock:
    now_s: float = 0.0

    def __call__(self) -> float:
        return self.now_s

    def advance(self, seconds: float) -> None:
        if seconds < 0:
            raise ValueError("Zeit läuft nicht rückwärts")
        self.now_s += seconds
