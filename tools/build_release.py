#!/usr/bin/env python3
"""Build the portable CLI wheel from this repository, never from a parent project."""
from pathlib import Path
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Check the committed artifact against its sources")
    args = parser.parse_args()
    if args.check:
        subprocess.run([sys.executable, str(ROOT / "tools/verify_release.py")], check=True)
        return
    assets = ROOT / "usb2grove/assets"
    assets.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="usb2grove-build-") as temp:
        temp = Path(temp)
        source = temp / "source"
        shutil.copytree(ROOT / "cli", source, ignore=shutil.ignore_patterns(
            "__pycache__", "*.egg-info", "build", "dist", "native", ".DS_Store"))
        env = os.environ.copy()
        env["SOURCE_DATE_EPOCH"] = "1767225600"
        subprocess.run([sys.executable, "-m", "pip", "wheel", "--no-deps", "--no-build-isolation",
                        "--no-index", "--no-cache-dir", "--wheel-dir", str(temp / "wheel"), str(source)],
                       env=env, check=True)
        wheel, = (temp / "wheel").glob("*.whl")
        with zipfile.ZipFile(wheel) as archive:
            if any("/native/" in item or item.lower().endswith((".dll", ".so", ".dylib", ".a", ".h"))
                   for item in archive.namelist()):
                raise SystemExit("Refusing to release vendor native resources")
        for old in assets.glob("usb2grove_cli-*.whl"):
            old.unlink()
        dest = assets / wheel.name
        shutil.copy2(wheel, dest)
        manifest = {"filename": dest.name, "sha256": hashlib.sha256(dest.read_bytes()).hexdigest()}
        (assets / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    subprocess.run([sys.executable, str(ROOT / "tools/verify_release.py")], check=True)


if __name__ == "__main__":
    main()
