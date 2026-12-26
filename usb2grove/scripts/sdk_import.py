"""Import a user-supplied WCH library without running SDK scripts."""
from __future__ import annotations

import contextlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import zipfile


class SDKImportError(RuntimeError):
    pass


_MAX_BYTES = 256 * 1024 * 1024
_MAX_ENTRIES = 20000
_MAX_ZIP_DEPTH = 4


def _library_kind(name: str, platform: str) -> str | None:
    name = name.lower()
    if platform == "windows" and name in ("ch347dll.dll", "ch347dlla64.dll"):
        return "dynamic"
    if platform == "linux" and (name == "libch347.so" or name.startswith("libch347.so.")):
        return "dynamic"
    if platform == "darwin":
        if name == "libch347.dylib":
            return "dynamic"
        if name == "libch347.a":
            return "static"
    return None


@contextlib.contextmanager
def sdk_candidates(source: Path, platform: str):
    """Yield libraries, extracting only relevant files to generated safe paths.

    WCH's macOS download contains LIB/lib.zip, so nested ZIPs are supported.
    Archive paths never become filesystem paths, and scripts are never extracted.
    """
    source = source.expanduser().resolve()
    if not source.exists():
        raise SDKImportError(f"SDK 路径不存在: {source}")
    with tempfile.TemporaryDirectory(prefix="usb2grove-sdk-") as temporary:
        root = Path(temporary)
        candidates = []
        budget = {"bytes": 0, "entries": 0}

        def unpack(archive: Path, label: str, depth: int) -> None:
            if depth > _MAX_ZIP_DEPTH:
                raise SDKImportError("SDK ZIP 嵌套层数过多，请先解压并指定库所在目录。")
            try:
                with zipfile.ZipFile(archive) as packed:
                    for entry in packed.infolist():
                        budget["entries"] += 1
                        if budget["entries"] > _MAX_ENTRIES:
                            raise SDKImportError("SDK ZIP 文件条目过多，请指定库所在子目录。")
                        if entry.is_dir():
                            continue
                        basename = entry.filename.replace("\\", "/").rsplit("/", 1)[-1]
                        kind = _library_kind(basename, platform)
                        nested = basename.lower().endswith(".zip")
                        if not kind and not nested:
                            continue
                        budget["bytes"] += entry.file_size
                        if budget["bytes"] > _MAX_BYTES:
                            raise SDKImportError("SDK ZIP 展开大小超过 256 MiB，请指定库所在子目录。")
                        destination = root / f"entry-{budget['entries']}" / basename
                        destination.parent.mkdir(parents=True)
                        with packed.open(entry) as reader, destination.open("wb") as writer:
                            shutil.copyfileobj(reader, writer)
                        item_label = f"{label}!{entry.filename}"
                        if nested:
                            unpack(destination, item_label, depth + 1)
                        else:
                            candidates.append((destination, kind, item_label))
            except (zipfile.BadZipFile, RuntimeError, OSError) as exc:
                if isinstance(exc, SDKImportError):
                    raise
                raise SDKImportError(f"无法读取 SDK ZIP {label}: {exc}") from exc

        files = sorted(source.rglob("*")) if source.is_dir() else [source]
        for item in files:
            if not item.is_file():
                continue
            kind = _library_kind(item.name, platform)
            if kind:
                candidates.append((item, kind, str(item)))
            elif item.suffix.lower() == ".zip":
                unpack(item, str(item), 0)
        if not candidates:
            raise SDKImportError(f"SDK 中未找到 {platform} 的 CH347 动态库或可用静态库。")
        yield candidates


def build_macos_library(archive: Path, destination: Path, machine: str) -> None:
    """Link the vendor archive for this Python process, using system tools only."""
    if machine not in ("arm64", "x86_64"):
        raise SDKImportError(f"不支持的 macOS Python 架构: {machine}")
    compiler = shutil.which("clang")
    if not compiler:
        raise SDKImportError(
            "SDK 只有 libch347.a；需要 Apple Command Line Tools 的 clang 进行链接。"
            "请安装后重试，或使用 --library 指定已构建的 libch347.dylib。"
        )
    command = [
        compiler, "-dynamiclib", "-O2", "-arch", machine,
        "-o", str(destination), "-Wl,-all_load", str(archive),
        "-Wl,-install_name,@rpath/libch347.dylib",
        "-framework", "IOKit", "-framework", "CoreFoundation",
    ]
    try:
        result = subprocess.run(command, capture_output=True, encoding="utf-8", errors="replace", timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise SDKImportError(f"链接 macOS 厂商库失败: {exc}") from exc
    if result.returncode:
        detail = (result.stderr or result.stdout).strip()
        raise SDKImportError(f"链接 macOS 厂商库失败: {detail}")


def copy_library(source: Path, destination: Path) -> None:
    """Replace a library atomically after the caller validates it."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    if source.resolve() == destination.resolve():
        return
    temporary = None
    try:
        descriptor, name = tempfile.mkstemp(prefix=".ch347-import-", dir=destination.parent)
        os.close(descriptor)
        temporary = Path(name)
        shutil.copy2(source, temporary)
        os.replace(temporary, destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
