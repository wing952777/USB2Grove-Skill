"""Opened CH347 interface handle."""
from __future__ import annotations

import threading
from typing import Optional

from .backend import Backend, get_backend
from .device import Device, FUNC_SPI_I2C, FUNC_UART
from .errors import DeviceBusy, DeviceNotFound, WrongInterface
from .i2c import I2C
from .uart import UART


class CH347:
    """One opened CH347 interface.

    A device carries either a UART or an I2C channel depending on its function;
    use :attr:`uart` / :attr:`i2c` and keep the reference.  Mode 2 exposes both
    as separate interfaces, so open two :class:`CH347` objects to use them
    simultaneously.

    Usable as a context manager::

        with ch347.open("mac:20000000") as link:
            link.uart.configure(baud=115200)
            link.uart.write(b"hi")
    """

    def __init__(self, device: Device, backend: Backend, handle: int,
                 timeout_ms: int = 2000) -> None:
        self.device = device
        self.backend = backend
        self.handle = handle
        self.timeout_ms = timeout_ms
        self._closed = False
        self._lock = threading.RLock()
        self._uart: Optional[UART] = None
        self._i2c: Optional[I2C] = None

    # -- channels ----------------------------------------------------------
    @property
    def role(self) -> Optional[str]:
        return self.device.role

    @property
    def uart(self) -> UART:
        if self.device.function != FUNC_UART and self.device.role != "uart":
            raise WrongInterface(f"{self.device.path} 是 I2C 接口，没有 UART 通道")
        if self._uart is None:
            self._uart = UART(self)
        return self._uart

    @property
    def i2c(self) -> I2C:
        if self.device.function != FUNC_SPI_I2C and self.device.role != "i2c":
            raise WrongInterface(f"{self.device.path} 是 UART 接口，没有 I2C 通道")
        if self._i2c is None:
            self._i2c = I2C(self)
        return self._i2c

    # -- lifecycle ---------------------------------------------------------
    @property
    def closed(self) -> bool:
        return self._closed

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
        self.backend.close(self.handle)

    def __enter__(self) -> "CH347":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def __del__(self) -> None:  # pragma: no cover - best-effort cleanup
        try:
            self.close()
        except Exception:
            pass

    def __repr__(self) -> str:
        state = "closed" if self._closed else "open"
        return f"<CH347 {self.device.path} role={self.role!r} {state}>"


def list_devices() -> list[Device]:
    """Enumerate CH347 interfaces visible to the platform vendor library."""
    return get_backend().enumerate_devices()


def open(path: str, *, timeout_ms: int = 2000) -> CH347:
    """Open the interface identified by ``path`` from :func:`list_devices`.

    The path is validated against a fresh enumeration so a stale identifier
    cannot claim an unrelated device.
    """
    backend = get_backend()
    for device in backend.enumerate_devices():
        if device.path == path:
            handle = backend.open(device)
            return CH347(device, backend, handle, timeout_ms=timeout_ms)
    raise DeviceNotFound(
        f"未找到 {path}；先调用 list_devices() 确认设备仍然连接"
    )


def open_all() -> list[CH347]:
    """Open every enumerated interface (handy for mode 2 boards)."""
    opened: list[CH347] = []
    backend = get_backend()
    for device in backend.enumerate_devices():
        try:
            handle = backend.open(device)
        except DeviceBusy:
            continue
        opened.append(CH347(device, backend, handle))
    return opened