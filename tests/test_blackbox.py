"""Black-Box-Tests: nur über die Kommandozeile, ohne Kenntnis der Interna."""

import hashlib
import json
import subprocess
import sys

import pytest


def run(*args):
    return subprocess.run([sys.executable, "-m", *args], capture_output=True, text=True, timeout=120)


def test_blackbox_bench_reports_expected_alarms():
    out = run("hgtb.bench")
    assert out.returncode == 0
    last = {line.split()[1]: line for line in out.stdout.splitlines() if line.startswith("t=06")}
    assert last["addr=1"].endswith("Alarme=-")
    assert "frozen_counter" in last["addr=2"]
    assert "swapped_sensors" in last["addr=3"]
    assert last["addr=4"].endswith("Alarme=-")
    assert "'checksum_errors': 1" in out.stdout


CASES = {
    "freigabe": ({"version": "1.5.0"}, "1.4.2", 0),
    "downgrade": ({"version": "1.4.1"}, "1.4.2", 1),
    "gleich": ({"version": "1.4.2"}, "1.4.2", 1),
    "falsches_produkt": ({"version": "1.5.0", "product": "HGW-200"}, "1.4.2", 1),
    "falscher_hash": ({"version": "1.5.0", "sha256": "0" * 64}, "1.4.2", 1),
    "vorabversion": ({"version": "1.5.0-rc.1"}, "1.4.2", 1),
    "rollback": ({"version": "1.5.0", "security_version": 1}, "1.4.2", 1),
    "pflichtfeld_fehlt": ({"version": None}, "1.4.2", 2),
    "unbekanntes_feld": ({"version": "1.5.0", "extra": 1}, "1.4.2", 2),
    "installiert_ungueltig": ({"version": "1.5.0"}, "1.4", 1),
}


@pytest.mark.parametrize("name", CASES)
def test_blackbox_release_gate_cli(tmp_path, name):
    overrides, installed, expected_exit = CASES[name]
    image = b"\x7fHGW" * 1000
    manifest = {"product": "HGW-100", "sha256": hashlib.sha256(image).hexdigest(), "security_version": 2}
    manifest.update(overrides)
    manifest = {k: v for k, v in manifest.items() if v is not None}
    (tmp_path / "fw.bin").write_bytes(image)
    (tmp_path / "fw.json").write_text(json.dumps(manifest))
    out = run(
        "hgtb.release_gate", "--image", str(tmp_path / "fw.bin"), "--manifest", str(tmp_path / "fw.json"),
        "--product", "HGW-100", "--installed", installed, "--security-version", "2", "--json",
    )
    assert out.returncode == expected_exit, out.stdout + out.stderr
    if expected_exit in (0, 1):
        assert json.loads(out.stdout)["passed"] is (expected_exit == 0)


def test_blackbox_rl_train_exports_header(tmp_path):
    out = run("hgtb.rl.train", "--episodes", "50", "--eval-episodes", "3", "--out", str(tmp_path))
    assert out.returncode == 0, out.stderr
    assert "Q-Learning" in out.stdout and "Heizkurve" in out.stdout
    header = (tmp_path / "rl_policy.h").read_text()
    assert "RL_POLICY[210]" in header
    json.loads((tmp_path / "q_table.json").read_text())
