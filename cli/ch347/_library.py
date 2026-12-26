"""Locate, load and prepare the platform vendor library.

Priority order for the library file:

1. ``CH347_LIB`` environment variable (an explicit file path);
2. the copy shipped inside this package (``native/<platform>/...``);
3. the system search path via :func:`ctypes.util.find_library`.

The WCH libraries print progress chatter with ``printf``; on macOS this lands on
stdout and would corrupt a JSON-RPC stream.  :func:`silence_vendor_output`
points file descriptor 1 at ``/dev/null`` while Python keeps a duplicate of the
original descriptor for its own writes.
"""
from __future__ import annotations

import ctypes
import ctypes.util
import os
import platform
import struct
import sys
import threading
from pathlib import Path
from typing import Optional

from .errors import LibraryNotFound

PACKAGE_DIR = Path(__file__).resolve().parent
NATIVE_DIR = PACKAGE_DIR / "native"

_lock = threading.RLock()
_lib: Optional[ctypes.CDLL] = None
_lib_path: Optional[Path] = None
_stdout_saved_fd: Optional[int] = None


def platform_key() -> str:
    """Return ``darwin``, ``linux`` or ``windows``."""
    system = platform.system()
    if system == "Darwin":
        return "darwin"
    if system == "Linux":
        return "linux"
    if system == "Windows":
        return "windows"
    raise LibraryNotFound(f"不支持的平台: {system}（仅支持 macOS / Linux / Windows）")


def linux_arch_dir() -> str:
    """Map ``platform.machine()`` to the WCH SDK directory name."""
    machine = platform.machine().lower()
    mapping = {
        "x86_64": "x64",
        "amd64": "x64",
        "i386": "x86",
        "i686": "x86",
        "aarch64": "aarch64",
        "arm64": "aarch64",
    }
    if machine in mapping:
        return mapping[machine]
    if machine.startswith("armv7") or machine.startswith("armv8"):
        # glibc distros use the hard-float build; musl/Buildroot often gnueabi.
        libc, _ = platform.libc_ver()
        return "arm-gnueabihf" if "glibc" in (libc or "").lower() else "arm-gnueabi"
    if machine.startswith("mips64"):
        return "mips64"
    if machine.startswith("mips"):
        return "mips32"
    raise LibraryNotFound(f"不支持的 Linux 架构: {machine}")


def windows_arch_dir() -> str:
    machine = platform.machine().lower()
    if struct.calcsize("P") * 8 == 32:
        return "x86"
    if machine in ("arm64", "aarch64"):
        return "arm64"
    return "amd64"


def candidate_paths() -> list[Path]:
    """All library files to try, in priority order."""
    override = os.environ.get("CH347_LIB")
    candidates: list[Path] = []
    if override:
        candidates.append(Path(override).expanduser())

    key = platform_key()
    if key == "darwin":
        candidates.append(NATIVE_DIR / "darwin" / "libch347.dylib")
    elif key == "linux":
        candidates.append(NATIVE_DIR / "linux" / linux_arch_dir() / "libch347.so")
    else:
        arch = windows_arch_dir()
        candidates.append(NATIVE_DIR / "windows" / arch / "CH347DLLA64.DLL")
        candidates.append(NATIVE_DIR / "windows" / arch / "CH347DLL.DLL")

    found = ctypes.util.find_library("ch347")
    if found:
        candidates.append(Path(found))
    return candidates


def find_library() -> Optional[Path]:
    """Return the first existing candidate, or ``None``."""
    override = os.environ.get("CH347_LIB")
    if override:
        path = Path(override).expanduser()
        if not path.is_file():
            raise LibraryNotFound(f"CH347_LIB 指定的库不存在或不是文件: {path}")
        return path
    for candidate in candidate_paths():
        if candidate.is_file():
            return candidate
    return None


def _validate_windows_library(path: Path) -> None:
    """Reject a DLL for another CPU before ctypes tries to load it."""
    arch = windows_arch_dir()
    expected = {"x86": 0x014C, "amd64": 0x8664, "arm64": 0xAA64}[arch]
    try:
        with path.open("rb") as stream:
            header = stream.read(64)
            if len(header) != 64 or header[:2] != b"MZ":
                raise ValueError("缺少 DOS 头")
            stream.seek(struct.unpack_from("<I", header, 60)[0])
            pe_header = stream.read(6)
            if len(pe_header) != 6 or pe_header[:4] != b"PE\0\0":
                raise ValueError("缺少 PE 头")
            machine = struct.unpack_from("<H", pe_header, 4)[0]
    except (OSError, ValueError) as exc:
        raise LibraryNotFound(f"无法读取 Windows DLL 架构 {path}: {exc}") from exc
    if machine != expected:
        names = {0x014C: "x86", 0x8664: "x86-64", 0xAA64: "ARM64"}
        actual = names.get(machine, f"0x{machine:04X}")
        raise LibraryNotFound(
            f"Windows DLL 架构不匹配：当前 Python 需要 {arch}，{path} 是 {actual}。"
            "请用 CH347_LIB 指向与 Python 架构匹配的 WCH DLL。"
        )


def silence_vendor_output() -> None:
    """Redirect the vendor library's ``printf`` chatter away from stdout."""
    global _stdout_saved_fd
    if _stdout_saved_fd is not None:
        return
    try:
        sys.stdout.flush()
    except Exception:  # pragma: no cover - defensive around redirected stdio
        pass
    saved = os.dup(1)
    devnull = os.open(os.devnull, os.O_WRONLY)
    try:
        os.dup2(devnull, 1)
    finally:
        os.close(devnull)
    _stdout_saved_fd = saved
    sys.stdout = os.fdopen(
        saved, "w", buffering=1, closefd=False,
        encoding=getattr(sys.stdout, "encoding", None) or "utf-8",
        errors=getattr(sys.stdout, "errors", None) or "backslashreplace",
    )


def restore_vendor_output() -> None:
    """Undo :func:`silence_vendor_output` (used by tests)."""
    global _stdout_saved_fd
    if _stdout_saved_fd is None:
        return
    try:
        sys.stdout.flush()
    except Exception:  # pragma: no cover
        pass
    os.dup2(_stdout_saved_fd, 1)
    os.close(_stdout_saved_fd)
    _stdout_saved_fd = None
    sys.stdout = os.fdopen(
        1, "w", buffering=1, closefd=False,
        encoding=getattr(sys.stdout, "encoding", None) or "utf-8",
        errors=getattr(sys.stdout, "errors", None) or "backslashreplace",
    )


def load_library(path: Optional[os.PathLike | str] = None) -> ctypes.CDLL:
    """Load the vendor library once per process and return the handle."""
    global _lib, _lib_path
    with _lock:
        if _lib is not None:
            return _lib
        target = Path(path) if path else find_library()
        if target is None or not target.is_file():
            key = platform_key()
            hint = {
                "darwin": "设置 CH347_LIB 指向 WCH libch347.dylib",
                "linux": "设置 CH347_LIB 指向与本机架构匹配的 WCH libch347.so",
                "windows": "设置 CH347_LIB 指向与 Python 架构匹配的 WCH CH347DLL.DLL / CH347DLLA64.DLL",
            }[key]
            raise LibraryNotFound(
                f"找不到 CH347 厂商库（{key}）：{hint}。"
                "使用 USB2Grove skill 时，可通过 setup_env.py 的 --sdk 或 --library 参数配置官方库。"
            )

        key = platform_key()
        if key == "windows":
            _validate_windows_library(target)
        silence_vendor_output()
        loader = ctypes.WinDLL if key == "windows" else ctypes.CDLL
        try:
            lib = loader(str(target))
        except OSError as exc:
            raise LibraryNotFound(f"加载 {target} 失败: {exc}") from exc
        _lib = lib
        _lib_path = target
        return lib


def library_path() -> Optional[Path]:
    return _lib_path


def library_info() -> dict:
    """Best-effort description of the loaded library."""
    lib = load_library()
    version = None
    getter = getattr(lib, "CH347GetLibInfo", None) or getattr(lib, "CH346GetLibInfo", None)
    if getter is not None:
        getter.argtypes = []
        getter.restype = ctypes.c_char_p
        try:
            raw = getter()
        except Exception:  # pragma: no cover - defensive around vendor calls
            raw = None
        if raw:
            version = raw.decode(errors="replace") if isinstance(raw, bytes) else str(raw)
    return {
        "platform": platform_key(),
        "path": str(_lib_path),
        "version": version,
        "python": platform.python_version(),
        "machine": platform.machine(),
    }


def reset() -> None:
    """Drop the cached library handle (tests only)."""
    global _lib, _lib_path
    with _lock:
        _lib = None
        _lib_path = None
