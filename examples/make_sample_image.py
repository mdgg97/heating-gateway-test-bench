"""Erzeugt ein Beispiel-Firmware-Image samt Manifest für das Release-Gate.

Aufruf: python examples/make_sample_image.py <ausgabeordner>
"""

import hashlib
import json
import sys
from pathlib import Path


def main(out_dir: str) -> None:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    image = b"\x7fHGW" + b"DEMO-FIRMWARE" * 512
    (out / "fw.bin").write_bytes(image)
    manifest = {
        "product": "HGW-100",
        "version": "1.5.0",
        "sha256": hashlib.sha256(image).hexdigest(),
        "size": len(image),
        "security_version": 3,
        "min_installed_version": "1.2.0",
    }
    (out / "fw.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Image und Manifest in {out}/ geschrieben")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "build")
