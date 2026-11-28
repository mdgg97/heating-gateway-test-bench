"""Statistik-Werkzeuge im Six-Sigma-Stil (ohne SciPy).

* ``cpk``             Prozessfähigkeit (ein- oder zweiseitig)
* ``wilson_interval`` Konfidenzintervall für Anteile (z. B. Ausfallrate)
* ``paired_t``        t-Statistik für gepaarte Stichproben
* ``t_critical_975``  kritischer Wert der t-Verteilung (zweiseitig, α = 0,05)
* ``dpmo`` / ``sigma_level``  Fehler pro Million Möglichkeiten und Sigma-Niveau
  (mit der üblichen Verschiebung um 1,5 σ)
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Sequence
from statistics import NormalDist

_T_975 = {
    1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365, 8: 2.306,
    9: 2.262, 10: 2.228, 11: 2.201, 12: 2.179, 13: 2.160, 14: 2.145, 15: 2.131,
    16: 2.120, 17: 2.110, 18: 2.101, 19: 2.093, 20: 2.086, 21: 2.080, 22: 2.074,
    23: 2.069, 24: 2.064, 25: 2.060, 26: 2.056, 27: 2.052, 28: 2.048, 29: 2.045,
    30: 2.042, 40: 2.021, 60: 2.000, 120: 1.980,
}


def cpk(data: Sequence[float], lsl: float | None = None, usl: float | None = None) -> float:
    if lsl is None and usl is None:
        raise ValueError("mindestens eine Spezifikationsgrenze angeben")
    if len(data) < 2:
        raise ValueError("mindestens zwei Messwerte nötig")
    mean = statistics.fmean(data)
    sd = statistics.stdev(data)
    if sd == 0:
        return math.inf
    sides = []
    if usl is not None:
        sides.append((usl - mean) / (3 * sd))
    if lsl is not None:
        sides.append((mean - lsl) / (3 * sd))
    return min(sides)


def wilson_interval(successes: int, n: int, confidence: float = 0.99) -> tuple[float, float]:
    if n <= 0 or not 0 <= successes <= n:
        raise ValueError("ungültige Stichprobe")
    z = NormalDist().inv_cdf(0.5 + confidence / 2)
    p = successes / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def paired_t(a: Sequence[float], b: Sequence[float]) -> float:
    if len(a) != len(b) or len(a) < 2:
        raise ValueError("gleich lange Stichproben mit n >= 2 nötig")
    diffs = [x - y for x, y in zip(a, b, strict=True)]
    sd = statistics.stdev(diffs)
    mean = statistics.fmean(diffs)
    if sd == 0:
        return math.inf if mean > 0 else (-math.inf if mean < 0 else 0.0)
    return mean / (sd / math.sqrt(len(diffs)))


def t_critical_975(df: int) -> float:
    """Konservativ: nächstkleinerer tabellierter Freiheitsgrad, ab 121 Normalverteilung."""
    if df < 1:
        raise ValueError("df >= 1")
    if df > 120:
        return 1.960
    return _T_975[max(k for k in _T_975 if k <= df)]


def dpmo(defects: int, units: int, opportunities_per_unit: int = 1) -> float:
    return defects / (units * opportunities_per_unit) * 1e6


def sigma_level(dpmo_value: float) -> float:
    if not 0 < dpmo_value < 1e6:
        raise ValueError("DPMO muss zwischen 0 und 1e6 liegen")
    return NormalDist().inv_cdf(1 - dpmo_value / 1e6) + 1.5
