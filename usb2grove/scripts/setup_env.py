#!/usr/bin/env python3
"""Install the bundled USB2Grove CLI and an optional user-provided WCH SDK."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import venv

from _console import configure_console
from sdk_import import SDKImportError, build_macos_library, copy_library, sdk_candidates


SKILL_ROOT = Path(__file__).resolve().parent.parent

_LIBRARY_LOCATION = """
import json, os, platform
from ch347 import _library
os.environ.pop('CH347_LIB', None)
root = _library.NATIVE_DIR.resolve()
paths = [str(p) for p in _library.candidate_paths()
         if p.is_absolute() and p.resolve().is_relative_to(root)]
print(json.dumps({'platform': _library.platform_key(), 'machine': platform.machine(), 'paths': paths}))
"""

_PROBE_LIBRARY = """
import sys
from ch347 import _library, _symbols
library = _library.load_library(sys.argv[1])
symbols = _symbols.declare(library, _library.platform_key())
if symbols.enumerator != 'devices':
    getattr(library, symbols.enumerator)
"""


class SetupError(RuntimeError):
    pass


def wheel_from_manifest(skill_root: Path) -> Path:
    """Check the release manifest and wheel bytes before changing any venv."""
    assets = skill_root / "assets"
    manifest = assets / "manifest.json"
    try:
        information = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SetupError(f"无法读取发布清单 {manifest}: {exc}") from exc
    if not isinstance(information, dict):
        raise SetupError("assets/manifest.json 必须是包含 filename 和 sha256 的对象。")
    name, expected = information.get("filename"), information.get("sha256")
    if (
        not isinstance(name, str) or not name.endswith(".whl")
        or any(character in name for character in ("/", "\\", ":", "\x00"))
        or name in (".", "..") or Path(name).name != name
    ):
        raise SetupError("发布清单 filename 必须是单个 wheel 文件名，不能包含目录或绝对路径。")
    if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", expected):
        raise SetupError("发布清单 sha256 必须是 64 位十六进制摘要。")
    wheel = assets / name
    if wheel.resolve().parent != assets.resolve():
        raise SetupError("发布清单中的 wheel 必须位于 skill 的 assets 目录中。")
    try:
        digest = hashlib.sha256()
        with wheel.open("rb") as reader:
            for chunk in iter(lambda: reader.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError as exc:
        raise SetupError(f"无法读取随 skill 分发的 CLI wheel {wheel}: {exc}") from exc
    if digest.hexdigest() != expected.lower():
        raise SetupError(f"CLI wheel 的 SHA-256 与发布清单不符: {wheel}；请重新取得完整发布包。")
    return wheel


def python_path(environment: Path) -> Path:
    return environment / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def child_environment() -> dict[str, str]:
    environment = os.environ.copy()
    for name in ("CH347_LIB", "PYTHONPATH", "PYTHONHOME"):
        environment.pop(name, None)
    environment["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    return environment


def display_command(arguments: list[str]) -> str:
    if os.name == "nt":
        # PowerShell's call operator handles executable paths containing spaces.
        return "& " + " ".join("'" + argument.replace("'", "''") + "'" for argument in arguments)
    return shlex.join(arguments)


def library_location(python: Path) -> dict:
    result = subprocess.run(
        [str(python), "-I", "-X", "utf8", "-c", _LIBRARY_LOCATION],
        capture_output=True, encoding="utf-8", errors="replace", env=child_environment(),
    )
    if result.returncode:
        raise SetupError(f"无法确定厂商库安装位置: {(result.stderr or result.stdout).strip()}")
    try:
        information = json.loads(result.stdout)
        if not information["paths"]:
            raise ValueError("没有包内库路径")
        return information
    except (KeyError, ValueError) as exc:
        raise SetupError(f"CLI 返回了无效的库安装位置: {result.stdout.strip()}") from exc


def probe_library(python: Path, library: Path) -> tuple[bool, str]:
    """Load and validate exports in a child, without calling hardware functions."""
    try:
        result = subprocess.run(
            [str(python), "-I", "-X", "utf8", "-c", _PROBE_LIBRARY, str(library.resolve())],
            capture_output=True, encoding="utf-8", errors="replace", env=child_environment(), timeout=20,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, str(exc)
    detail = (result.stderr or result.stdout).strip()
    return result.returncode == 0, detail or f"库检查进程退出码 {result.returncode}"


def destination_for(information: dict, source: Path) -> Path:
    candidates = [Path(value) for value in information["paths"]]
    return next((p for p in candidates if p.name.lower() == source.name.lower()), candidates[0])


def install_library(python: Path, source: Path, information: dict) -> Path:
    source = source.expanduser().resolve()
    if not source.is_file():
        raise SetupError(f"厂商动态库不存在: {source}")
    valid, detail = probe_library(python, source)
    if not valid:
        raise SetupError(
            f"厂商库不可用于当前 Python（架构、依赖或导出符号不匹配）: {source}\n{detail}"
        )
    destination = destination_for(information, source)
    copy_library(source, destination)
    print(f"已导入厂商库: {destination}", flush=True)
    return destination


def install_sdk(python: Path, source: Path, information: dict) -> Path:
    errors = []
    with sdk_candidates(source, information["platform"]) as candidates:
        # Prefer an existing dynamic library; filenames alone never select an ABI.
        for candidate, kind, label in candidates:
            if kind != "dynamic":
                continue
            valid, detail = probe_library(python, candidate)
            if valid:
                destination = destination_for(information, candidate)
                copy_library(candidate, destination)
                print(f"已从 {label} 导入厂商库: {destination}", flush=True)
                return destination
            errors.append(f"{label}: {detail}")
        for candidate, kind, label in candidates:
            if kind != "static" or information["platform"] != "darwin":
                continue
            try:
                with tempfile.TemporaryDirectory(prefix="usb2grove-link-") as temporary:
                    dynamic = Path(temporary) / "libch347.dylib"
                    build_macos_library(candidate, dynamic, information["machine"])
                    return install_library(python, dynamic, information)
            except (SDKImportError, SetupError) as exc:
                errors.append(f"{label}: {exc}")
    raise SetupError("SDK 中没有可用于当前 Python 的 CH347 库。\n" + "\n".join(errors))


def prepare_environment(environment: Path, wheel: Path) -> Path:
    python = python_path(environment)
    if environment.exists() and not (environment / "pyvenv.cfg").is_file():
        if any(environment.iterdir()):
            raise SetupError(f"目标目录不是虚拟环境且非空，未修改: {environment}")
    if not python.is_file():
        print(f"创建 Python 环境: {environment}", flush=True)
        venv.EnvBuilder(with_pip=True).create(environment)
    result = subprocess.run(
        [str(python), "-I", "-X", "utf8", "-m", "pip", "install", "--no-index", "--no-deps",
         "--no-cache-dir", "--force-reinstall", str(wheel)],
        env=child_environment(),
    )
    if result.returncode:
        raise SetupError(
            "CLI 离线安装失败。请确认当前 Python 提供 venv 与 ensurepip；"
            "部分 Linux 发行版需要先安装 python3-venv。"
        )
    return python


def main(argv: list[str] | None = None) -> int:
    configure_console()
    parser = argparse.ArgumentParser(description="离线安装 USB2Grove CLI，并导入用户提供的 WCH 库。")
    parser.add_argument("--venv", type=Path, help="虚拟环境路径，默认 skill/.venv；也可设置 USB2GROVE_VENV")
    library = parser.add_mutually_exclusive_group()
    library.add_argument("--library", type=Path, help="与当前 Python 架构匹配的 WCH 动态库文件")
    library.add_argument("--sdk", type=Path, help="用户取得的 WCH SDK ZIP 或目录，可包含嵌套 ZIP")
    arguments = parser.parse_args(argv)
    if sys.version_info < (3, 9):
        print("需要 Python 3.9 或更新版本。", file=sys.stderr)
        return 2
    environment = (arguments.venv or Path(os.environ.get("USB2GROVE_VENV", str(SKILL_ROOT / ".venv")))).expanduser().resolve()
    try:
        wheel = wheel_from_manifest(SKILL_ROOT)
    except SetupError as exc:
        print(f"发布包校验失败: {exc}\n尚未创建或修改虚拟环境。", file=sys.stderr)
        return 2
    try:
        python = prepare_environment(environment, wheel)
        if arguments.library or arguments.sdk:
            information = library_location(python)
            if arguments.library:
                install_library(python, arguments.library, information)
            else:
                install_sdk(python, arguments.sdk, information)
        print("检查 CLI 和厂商库（不访问 USB 设备）…", flush=True)
        result = subprocess.run(
            [str(python), "-I", "-X", "utf8", "-m", "usb2grove", "doctor", "--no-device", "--json"],
            env=child_environment(),
        )
        if result.returncode:
            command = display_command([
                sys.executable, str(Path(__file__).resolve()), "--venv", str(environment),
                "--sdk", "/path/to/WCH-SDK.zip",
            ])
            print(
                f"环境已保留: {environment}\n"
                f"若诊断提示缺少厂商库，请提供自行取得的 WCH SDK 并重试:\n{command}\n"
                "也可将 --sdk 替换为 --library，并指定匹配当前 Python 架构的动态库文件。"
                "其他问题请按上方 doctor 结果处理。",
                file=sys.stderr,
            )
            return result.returncode if result.returncode > 0 else 2
        print(f"环境已就绪: {environment}", flush=True)
        if environment != (SKILL_ROOT / ".venv").resolve():
            print(f"通过 launcher 使用此环境时，请设置 USB2GROVE_VENV={environment}", flush=True)
        return 0
    except (SetupError, SDKImportError, OSError, subprocess.SubprocessError) as exc:
        print(f"安装未完成: {exc}\n环境保留在: {environment}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
