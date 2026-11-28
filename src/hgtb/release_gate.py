"""Release-Gate für Firmware-Images des Gateways.

Ein Image wird nur freigegeben, wenn alle Prüfungen bestehen:

* Produktkennung passt zum Zielgerät
* Image nicht leer, Größe passt zum Manifest (falls angegeben)
* SHA-256 des Images entspricht dem Manifest
* Version ist gültiges SemVer (X.Y.Z), keine Vorabversion (außer explizit erlaubt)
* Downgrade-Schutz: neue Version > installierte Version
* Update-Pfad: installierte Version >= ``min_installed_version`` (falls gesetzt)
* Anti-Rollback: ``security_version`` des Images >= Sicherheitszähler des Geräts

Aufruf als CLI: ``hgtb-release-gate --image fw.bin --manifest fw.json
--product HGW-100 --installed 1.4.2`` (Exit-Code 0 = freigegeben, 1 = abgelehnt,
2 = Eingabefehler).
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import re
import sys
from dataclasses import asdict, dataclass, field
from functools import total_ordering
from pathlib import Path

_SEMVER = re.compile(
    r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-([0-9A-Za-z]+(?:\.[0-9A-Za-z]+)*))?$"
)
_SHA256 = re.compile(r"^[0-9a-fA-F]{64}$")


class ManifestError(ValueError):
    pass


@total_ordering
@dataclass(frozen=True)
class Version:
    major: int
    minor: int
    patch: int
    prerelease: str | None = None

    @classmethod
    def parse(cls, text: str) -> Version:
        match = _SEMVER.match(text.strip())
        if not match:
            raise ValueError(f"ungültige Version: {text!r}")
        major, minor, patch, pre = match.groups()
        return cls(int(major), int(minor), int(patch), pre)

    @property
    def is_prerelease(self) -> bool:
        return self.prerelease is not None

    def _key(self) -> tuple:
        # SemVer 2.0.0 §11: Vorabversion < Release; Kennungen einzeln vergleichen,
        # numerische numerisch und kleiner als alphanumerische (rc.2 < rc.10).
        if self.prerelease is None:
            return (self.major, self.minor, self.patch, 1, ())
        ids = tuple(
            (0, int(part), "") if part.isdigit() else (1, 0, part)
            for part in self.prerelease.split(".")
        )
        return (self.major, self.minor, self.patch, 0, ids)

    def __lt__(self, other: object) -> bool:
        if not isinstance(other, Version):
            return NotImplemented
        return self._key() < other._key()

    def __str__(self) -> str:
        base = f"{self.major}.{self.minor}.{self.patch}"
        return f"{base}-{self.prerelease}" if self.prerelease else base


@dataclass(frozen=True)
class FirmwareManifest:
    product: str
    version: str
    sha256: str
    size: int | None = None
    security_version: int = 0
    min_installed_version: str | None = None

    @classmethod
    def from_dict(cls, data: dict) -> FirmwareManifest:
        if not isinstance(data, dict):
            raise ManifestError("Manifest muss ein JSON-Objekt sein")
        missing = [k for k in ("product", "version", "sha256") if k not in data]
        if missing:
            raise ManifestError(f"Pflichtfelder fehlen: {missing}")
        known = {f for f in cls.__dataclass_fields__}
        unknown = set(data) - known
        if unknown:
            raise ManifestError(f"unbekannte Felder: {sorted(unknown)}")
        for key in ("product", "version", "sha256"):
            if not isinstance(data[key], str) or not data[key]:
                raise ManifestError(f"{key} muss ein nicht leerer String sein")
        for key in ("size", "security_version"):
            value = data.get(key)
            if value is None and key == "size":
                continue
            # bool ist in Python eine int-Unterklasse und wird ausdrücklich abgelehnt
            if key in data and (not isinstance(value, int) or isinstance(value, bool) or value < 0):
                raise ManifestError(f"{key} muss eine ganze Zahl >= 0 sein")
        min_installed = data.get("min_installed_version")
        if min_installed is not None and not isinstance(min_installed, str):
            raise ManifestError("min_installed_version muss ein String sein")
        return cls(**data)

    @classmethod
    def load(cls, path: str | Path) -> FirmwareManifest:
        try:
            return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))
        except json.JSONDecodeError as exc:
            raise ManifestError(f"Manifest ist kein gültiges JSON: {exc}") from exc


@dataclass(frozen=True)
class DeviceState:
    product: str
    installed_version: str
    security_version: int = 0


@dataclass(frozen=True)
class CheckResult:
    name: str
    passed: bool
    detail: str


@dataclass
class GateResult:
    checks: list[CheckResult] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return bool(self.checks) and all(c.passed for c in self.checks)

    @property
    def failures(self) -> list[CheckResult]:
        return [c for c in self.checks if not c.passed]

    def check(self, name: str) -> CheckResult:
        return next(c for c in self.checks if c.name == name)

    def to_dict(self) -> dict:
        return {"passed": self.passed, "checks": [asdict(c) for c in self.checks]}


def evaluate_release(
    image: bytes,
    manifest: FirmwareManifest,
    device: DeviceState,
    *,
    allow_prerelease: bool = False,
) -> GateResult:
    result = GateResult()

    def add(name: str, ok: object, detail: str) -> None:
        result.checks.append(CheckResult(name, bool(ok), detail))

    add(
        "product",
        manifest.product == device.product,
        f"Image für {manifest.product!r}, Gerät ist {device.product!r}",
    )

    size_ok = len(image) > 0 and (manifest.size is None or manifest.size == len(image))
    add("size", size_ok, f"{len(image)} Bytes, Manifest: {manifest.size}")

    if not _SHA256.match(manifest.sha256 or ""):
        add("sha256", False, "Manifest enthält keinen gültigen SHA-256-Hexwert")
    else:
        actual = hashlib.sha256(image).hexdigest()
        add(
            "sha256",
            hmac.compare_digest(actual, manifest.sha256.lower()),
            f"berechnet {actual}",
        )

    try:
        new = Version.parse(manifest.version)
    except ValueError as exc:
        new = None
        add("version_format", False, str(exc))
    else:
        add("version_format", True, str(new))

    try:
        installed = Version.parse(device.installed_version)
    except ValueError as exc:
        installed = None
        add("installed_version", False, str(exc))
    else:
        add("installed_version", True, str(installed))

    if new is not None:
        add(
            "prerelease",
            allow_prerelease or not new.is_prerelease,
            "Vorabversion" if new.is_prerelease else "Release",
        )

    if new is not None and installed is not None:
        add("no_downgrade", new > installed, f"{installed} -> {new}")
        if manifest.min_installed_version:
            try:
                minimum = Version.parse(manifest.min_installed_version)
            except ValueError as exc:
                add("update_path", False, str(exc))
            else:
                add(
                    "update_path",
                    installed >= minimum,
                    f"installiert {installed}, mindestens {minimum} nötig",
                )

    add(
        "anti_rollback",
        manifest.security_version >= device.security_version,
        f"Image {manifest.security_version}, Gerät {device.security_version}",
    )
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Release-Gate für Gateway-Firmware")
    parser.add_argument("--image", required=True, type=Path)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--product", required=True)
    parser.add_argument("--installed", required=True, help="installierte Version")
    parser.add_argument("--security-version", type=int, default=0)
    parser.add_argument("--allow-prerelease", action="store_true")
    parser.add_argument("--json", action="store_true", help="Ergebnis als JSON ausgeben")
    args = parser.parse_args(argv)

    try:
        manifest = FirmwareManifest.load(args.manifest)
        image = args.image.read_bytes()
    except (OSError, ManifestError, TypeError) as exc:
        print(f"FEHLER: {exc}", file=sys.stderr)
        return 2

    result = evaluate_release(
        image,
        manifest,
        DeviceState(args.product, args.installed, args.security_version),
        allow_prerelease=args.allow_prerelease,
    )
    if args.json:
        print(json.dumps(result.to_dict(), indent=2, ensure_ascii=False))
    else:
        for c in result.checks:
            print(f"[{'OK ' if c.passed else 'NOK'}] {c.name:<18} {c.detail}")
        print("FREIGEGEBEN" if result.passed else "ABGELEHNT")
    return 0 if result.passed else 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
