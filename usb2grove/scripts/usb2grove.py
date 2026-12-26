#!/usr/bin/env python3
"""Run this skill's isolated CLI from any working directory."""
from __future__ import annotations

import os
from pathlib import Path
import shlex
import subprocess
import sys

from _console import configure_console


SKILL_ROOT = Path(__file__).resolve().parent.parent


def main(argv: list[str] | None = None) -> int:
    configure_console()
    arguments = sys.argv[1:] if argv is None else argv
    environment = Path(os.environ.get("USB2GROVE_VENV", str(SKILL_ROOT / ".venv"))).expanduser().resolve()
    python = environment / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.is_file() or not (environment / "pyvenv.cfg").is_file():
        command = [sys.executable, str(SKILL_ROOT / "scripts" / "setup_env.py"), "--venv", str(environment)]
        if os.name == "nt":
            rendered = "& " + " ".join("'" + value.replace("'", "''") + "'" for value in command)
        else:
            rendered = shlex.join(command)
        print(f"USB2Grove 环境尚未安装。请运行:\n{rendered}", file=sys.stderr)
        return 2
    try:
        return subprocess.call([str(python), "-I", "-X", "utf8", "-m", "usb2grove", *arguments])
    except KeyboardInterrupt:
        return 130
    except OSError as exc:
        print(f"无法启动 USB2Grove: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
