#!/usr/bin/env python3
"""Check source/artifact agreement and independent skill packaging."""
from pathlib import Path
import base64
import csv
import hashlib
import io
import json
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def verify():
    assets = ROOT / "usb2grove/assets"
    manifest = json.loads((assets / "manifest.json").read_text(encoding="utf-8"))
    wheel = assets / manifest["filename"]
    assert wheel.parent == assets and wheel.suffix == ".whl", "Invalid wheel name"
    assert hashlib.sha256(wheel.read_bytes()).hexdigest() == manifest["sha256"], "Wheel checksum mismatch"
    with zipfile.ZipFile(wheel) as archive:
        names = archive.namelist()
        assert len(names) == len(set(names)), "Duplicate wheel entries"
        assert not any("/native/" in name for name in names), "Native SDK leaked into public artifact"
        expected = {str(file.relative_to(ROOT / "cli")).replace("\\", "/"): file.read_bytes()
                    for package in ("ch347", "usb2grove")
                    for file in (ROOT / "cli" / package).glob("*.py")}
        actual = {name: archive.read(name) for name in names if name.endswith(".py")}
        assert actual == expected, "CLI source changed; rebuild the committed wheel"
        records, = [name for name in names if name.endswith(".dist-info/RECORD")]
        for name, digest, size in csv.reader(io.StringIO(archive.read(records).decode())):
            if name == records:
                continue
            data = archive.read(name)
            wanted = "sha256=" + base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
            assert digest == wanted and int(size) == len(data), f"Invalid RECORD: {name}"
        metadata, = [name for name in names if name.endswith(".dist-info/METADATA")]
        assert b"Name: usb2grove-cli" in archive.read(metadata)
        assert any(name.endswith("/LICENSE") for name in names), "Missing CLI license"
        assert set(names) == {row[0] for row in csv.reader(io.StringIO(archive.read(records).decode()))}, "Incomplete RECORD"
    assert (ROOT / "LICENSE").read_bytes() == (ROOT / "usb2grove/LICENSE").read_bytes()
    assert (ROOT / "LICENSE").read_bytes() == (ROOT / "cli/LICENSE").read_bytes()
    assert (ROOT / "usb2grove/scripts/setup_env.py").is_file()
    assert (ROOT / "usb2grove/scripts/usb2grove.py").is_file()
    print(f"Release verified: {wheel.name}; {len(expected)} Python files, no bundled WCH SDK")


if __name__ == "__main__":
    verify()
