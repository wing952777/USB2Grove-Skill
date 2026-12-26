"""Platform backend base class and factory.

Each platform module implements:

* how the vendor library enumerates interfaces,
* how a handle is opened and closed (macOS ``uint32`` handle, Linux ``int fd``,
  Windows ``ULONG`` index),
* anything else where the three SDKs differ.

The shared UART/I2C transfers live here and only call ``self.symbols``.
"""
from __future__ import annotations

import ctypes
import threading
from typing import Optional

from ._library import load_library, platform_key
from ._symbols import Symbols, declare
from .device import Device
from .errors import CH347Error, TransferFailed

_lock = threading.RLock()
_backend: Optional["Backend"] = None


class Backend:
    """Common vendor-library operations; subclasses provide open/close/enumerate."""

    platform = ""

    def __init__(self, symbols: Symbols) -> None:
        self.symbols = symbols
        self._opened: dict[int, str] = {}

    # -- platform specific -------------------------------------------------
    def init_library(self) -> None:
        """Called once after loading (macOS needs ``CH34xInit``)."""

    def enumerate_devices(self) -> list[Device]:
        raise NotImplementedError

    def _open_handle(self, device: Device) -> int:
        raise NotImplementedError

    def _close_handle(self, handle: int) -> None:
        raise NotImplementedError

    # -- shared transport --------------------------------------------------
    def open(self, device: Device) -> int:
        handle = self._open_handle(device)
        self._opened[handle] = device.role or ""
        return handle

    def close(self, handle: int) -> None:
        with _lock:
            if handle not in self._opened:
                return
            try:
                self._close_handle(handle)
            finally:
                self._opened.pop(handle, None)

    def set_timeout(self, handle: int, write_ms: int, read_ms: int) -> None:
        if not self.symbols.set_timeout(handle, int(write_ms), int(read_ms)):
            raise CH347Error("设置 USB 超时失败")

    def uart_init(
        self,
        handle: int,
        *,
        baud_rate: int,
        data_bits: int,
        parity_code: int,
        stop_code: int,
        byte_timeout: int,
    ) -> None:
        ok = self.symbols.uart_init(
            handle, int(baud_rate), int(data_bits), int(parity_code), int(stop_code),
            int(byte_timeout),
        )
        if not ok:
            raise CH347Error("CH347Uart_Init 失败")

    def uart_write(self, handle: int, data: bytes) -> int:
        payload = bytes(data)
        if not payload:
            return 0
        written = 0
        # The library rejects buffers larger than one internal page.
        for offset in range(0, len(payload), 4096):
            chunk = payload[offset:offset + 4096]
            buffer = ctypes.create_string_buffer(chunk, len(chunk))
            length = ctypes.c_uint32(len(chunk))
            if not self.symbols.uart_write(handle, buffer, ctypes.byref(length)):
                raise CH347Error(f"CH347Uart_Write 失败（已写入 {written} 字节）")
            written += int(length.value)
        return written

    def uart_read(self, handle: int, max_bytes: int) -> bytes:
        buffer = ctypes.create_string_buffer(4096)
        chunks: list[bytes] = []
        total = 0
        while total < max_bytes:
            length = ctypes.c_uint32(min(4096, max_bytes - total))
            if not self.symbols.uart_read(handle, buffer, ctypes.byref(length)):
                break
            chunk = buffer.raw[: int(length.value)]
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
        return b"".join(chunks)

    def i2c_set(self, handle: int, mode: int) -> None:
        if not self.symbols.i2c_set(handle, int(mode)):
            raise CH347Error("CH347I2C_Set 失败")

    def i2c_set_stretch(self, handle: int, enable: bool) -> None:
        if not self.symbols.i2c_set_stretch(handle, bool(enable)):
            raise CH347Error("CH347I2C_SetStretch 失败")

    def i2c_transfer(
        self,
        handle: int,
        write: bytes,
        read_length: int,
        *,
        pure_read: bool = False,
    ) -> tuple[int, bytes]:
        payload = bytes(write)
        write_buffer = ctypes.create_string_buffer(payload, max(1, len(payload)))
        read_buffer = ctypes.create_string_buffer(max(1, read_length))

        # macOS/Linux use ``int *``; Windows uses ``ULONG *``.
        if self.platform == "windows":
            ack_count = ctypes.c_uint32(0)
            ack_ref = ctypes.byref(ack_count)
        else:
            ack_count = ctypes.c_int(0)
            ack_ref = ctypes.byref(ack_count)

        ok = self.symbols.i2c_transfer_retack(
            handle,
            len(payload),
            write_buffer,
            int(read_length),
            read_buffer if read_length else None,
            ack_ref,
        )
        acks = int(ack_count.value)
        if not ok:
            # A NACKed address probe is a normal result; only a partially ACKed
            # transfer is an error.
            if acks == 0:
                return 0, b""
            raise TransferFailed("CH347StreamI2C 失败（部分字节已 ACK）")

        # ``acks`` counts each ACKed byte. A pure read is just the address byte
        # (with its read bit), a plain write is the address byte plus each data
        # byte, and a write-then-read adds the repeated-START address. A short
        # count therefore means the device never answered and the read buffer
        # must be discarded instead of returning stale bytes.
        if pure_read:
            required = 1
        else:
            required = len(payload) + int(bool(read_length))
        if acks < required:
            return acks, b""
        return acks, (read_buffer.raw[:read_length] if read_length else b"")


def _build_backend(symbols: Symbols) -> Backend:
    key = platform_key()
    if key == "darwin":
        from ._darwin import DarwinBackend

        return DarwinBackend(symbols)
    if key == "linux":
        from ._linux import LinuxBackend

        return LinuxBackend(symbols)
    from ._windows import WindowsBackend

    return WindowsBackend(symbols)


def get_backend(lib_path: Optional[str] = None) -> Backend:
    """Return the process-wide backend, loading the vendor library on demand."""
    global _backend
    with _lock:
        if _backend is not None:
            return _backend
        lib = load_library(lib_path)
        key = platform_key()
        symbols = declare(lib, key)
        backend = _build_backend(symbols)
        backend.init_library()
        _backend = backend
        return backend


def reset_backend() -> None:
    """Forget the cached backend (tests only)."""
    global _backend
    with _lock:
        _backend = None


def describe() -> dict:
    """Diagnostic summary used by the ``--selfcheck`` command."""
    from ._library import library_info

    return library_info()