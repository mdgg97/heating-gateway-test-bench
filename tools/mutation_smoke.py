"""Mutationstest (Stichprobe): baut gezielte Fehler ein und prüft, ob die
Testsuite sie findet ("Mutant getötet"). Misst die Wirksamkeit der Tests,
nicht nur ihre Anzahl.

Aufruf: python tools/mutation_smoke.py
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

MUTANTS = [
    ("mbus.py", "return sum(data) & 0xFF", "return sum(data) & 0x7F", "Prüfsumme nur 7 Bit"),
    ("mbus.py", "        if raw[4] != STOP:", "        if False:", "Stoppzeichen Kurzrahmen ignoriert"),
    ("mbus.py", "if hi > 9 or lo > 9:", "if False:", "ungültige BCD-Ziffer akzeptiert"),
    ("gateway.py", "for _ in range(self.retries + 1):", "for _ in range(self.retries):", "eine Wiederholung zu wenig"),
    ("gateway.py", "r.flow_temp_c + self.temp_hysteresis_k < r.return_temp_c",
     "r.flow_temp_c - self.temp_hysteresis_k < r.return_temp_c", "Hysterese falsches Vorzeichen"),
    ("gateway.py", "state.stalled_polls >= self.frozen_after_polls", "state.stalled_polls > self.frozen_after_polls",
     "Frozen-Schwelle um 1 verschoben"),
    ("gateway.py", "state.fcb = not state.fcb", "pass", "FCB toggelt nicht"),
    ("release_gate.py", 'add("no_downgrade", new > installed', 'add("no_downgrade", new >= installed',
     "gleiche Version erlaubt"),
    ("release_gate.py", "manifest.security_version >= device.security_version",
     "manifest.security_version > device.security_version", "Anti-Rollback zu streng"),
    ("controller.py", "if not reg.minimum <= value <= reg.maximum:", "if not reg.minimum < value <= reg.maximum:",
     "Minimum ausgeschlossen"),
    ("controller.py", "self.outdoor_temp_c >= room - HEATING_LIMIT_K", "self.outdoor_temp_c > room - HEATING_LIMIT_K",
     "Heizgrenze verschoben"),
    ("heat_meter.py", "CP_WATER = 4186.0", "CP_WATER = 4190.0", "falsche Wärmekapazität"),
    ("heat_meter.py", "if fcb == self._last_fcb", "if fcb != self._last_fcb", "FCB-Logik invertiert"),
    ("bus.py", "out[i] &= byte", "out[i] |= byte", "Kollision ODER statt UND"),
    ("stats.py", "z = NormalDist().inv_cdf(0.5 + confidence / 2)", "z = NormalDist().inv_cdf(confidence)",
     "einseitiges statt zweiseitiges Intervall"),
    ("rl/env.py", "self.room_setpoint() - cfg.comfort_tolerance_k", "self.room_setpoint() + cfg.comfort_tolerance_k",
     "Komforttoleranz falsch"),
]


def main() -> int:
    killed = 0
    for i, (rel, old, new, desc) in enumerate(MUTANTS, 1):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "repo"
            shutil.copytree(ROOT, work, ignore=shutil.ignore_patterns(".v*", ".venv", "__pycache__", "build"))
            target = work / "src" / "hgtb" / rel
            text = target.read_text(encoding="utf-8")
            if text.count(old) != 1:
                print(f"[{i:02d}] FEHLER: Muster nicht eindeutig in {rel}: {old!r}")
                return 2
            target.write_text(text.replace(old, new), encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, "-m", "pytest", "-x", "-q", "-p", "no:cacheprovider"],
                cwd=work, capture_output=True, text=True, env={"PYTHONPATH": str(work / "src"), "PATH": ""},
            )
            dead = proc.returncode != 0
            killed += dead
            print(f"[{i:02d}] {'getötet  ' if dead else 'ÜBERLEBT '} {rel:<16} {desc}")
    score = 100 * killed / len(MUTANTS)
    print(f"Mutation-Score: {killed}/{len(MUTANTS)} = {score:.0f} %")
    return 0 if killed == len(MUTANTS) else 1


if __name__ == "__main__":
    raise SystemExit(main())
