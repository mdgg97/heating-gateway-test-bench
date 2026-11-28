import hashlib
import json

import pytest

from hgtb.release_gate import DeviceState, FirmwareManifest, Version, evaluate_release, main

IMAGE = b"\x7fHGW" + bytes(range(256)) * 16


def manifest(**overrides):
    data = {
        "product": "HGW-100",
        "version": "1.5.0",
        "sha256": hashlib.sha256(IMAGE).hexdigest(),
        "size": len(IMAGE),
        "security_version": 3,
    }
    data.update(overrides)
    return FirmwareManifest.from_dict(data)


DEVICE = DeviceState(product="HGW-100", installed_version="1.4.2", security_version=3)


def test_valid_image_passes_all_checks():
    result = evaluate_release(IMAGE, manifest(), DEVICE)
    assert result.passed, result.failures
    assert {c.name for c in result.checks} >= {
        "product", "size", "sha256", "version_format", "installed_version", "prerelease",
        "no_downgrade", "anti_rollback",
    }


def test_integrity_checks_hash_size_and_product():
    tampered = IMAGE[:-1] + b"\x00"
    assert evaluate_release(tampered, manifest(), DEVICE).failures[0].name == "sha256"
    assert not evaluate_release(IMAGE, manifest(size=10), DEVICE).check("size").passed
    assert not evaluate_release(IMAGE, manifest(sha256="xyz"), DEVICE).check("sha256").passed
    assert not evaluate_release(IMAGE, manifest(product="HGW-200"), DEVICE).check("product").passed
    assert not evaluate_release(b"", manifest(size=None), DEVICE).passed


def test_downgrade_and_rollback_protection():
    same = evaluate_release(IMAGE, manifest(version="1.4.2"), DEVICE)
    older = evaluate_release(IMAGE, manifest(version="1.3.9"), DEVICE)
    assert not same.check("no_downgrade").passed
    assert not older.check("no_downgrade").passed
    rollback = evaluate_release(IMAGE, manifest(security_version=2), DEVICE)
    assert [c.name for c in rollback.failures] == ["anti_rollback"]
    path = evaluate_release(IMAGE, manifest(version="2.0.0", min_installed_version="1.5.0"), DEVICE)
    assert [c.name for c in path.failures] == ["update_path"]


def test_version_format_and_prerelease_policy():
    assert Version.parse("1.10.0") > Version.parse("1.9.9")
    assert Version.parse("2.0.0-rc.1") < Version.parse("2.0.0")
    # Regression: SemVer §11 – numerische Kennungen numerisch vergleichen
    assert Version.parse("2.0.0-rc.10") > Version.parse("2.0.0-rc.2")
    assert Version.parse("2.0.0-alpha") < Version.parse("2.0.0-alpha.1") < Version.parse("2.0.0-beta")
    assert Version.parse("2.0.0-1") < Version.parse("2.0.0-alpha")
    for bad in ("1.5", "01.2.3", "v1.2.3", "1.2.3.4"):
        with pytest.raises(ValueError):
            Version.parse(bad)
    assert not evaluate_release(IMAGE, manifest(version="1.5"), DEVICE).passed
    rc = manifest(version="1.5.0-rc.2")
    assert not evaluate_release(IMAGE, rc, DEVICE).check("prerelease").passed
    assert evaluate_release(IMAGE, rc, DEVICE, allow_prerelease=True).passed


def test_cli_exit_codes(tmp_path, capsys):
    image = tmp_path / "fw.bin"
    image.write_bytes(IMAGE)
    good = tmp_path / "good.json"
    good.write_text(json.dumps({"product": "HGW-100", "version": "1.5.0",
                                "sha256": hashlib.sha256(IMAGE).hexdigest()}))
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"product": "HGW-100", "version": "1.4.0",
                               "sha256": hashlib.sha256(IMAGE).hexdigest()}))
    broken = tmp_path / "broken.json"
    broken.write_text("{nicht json")
    args = ["--image", str(image), "--product", "HGW-100", "--installed", "1.4.2"]

    assert main(args + ["--manifest", str(good), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["passed"] is True
    assert main(args + ["--manifest", str(bad)]) == 1
    assert "ABGELEHNT" in capsys.readouterr().out
    assert main(args + ["--manifest", str(broken)]) == 2
    # Regression: falsche Datentypen im Manifest -> Eingabefehler (2), kein Traceback
    sha = hashlib.sha256(IMAGE).hexdigest()
    for bad_types in (
        {"product": "HGW-100", "version": 1.5, "sha256": sha},
        {"product": "HGW-100", "version": "1.5.0", "sha256": sha, "security_version": "3"},
        {"product": "HGW-100", "version": "1.5.0", "sha256": sha, "size": True},
        [1, 2],
    ):
        typed = tmp_path / "typed.json"
        typed.write_text(json.dumps(bad_types))
        assert main(args + ["--manifest", str(typed)]) == 2
