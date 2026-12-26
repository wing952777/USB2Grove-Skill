"""In-memory backend used by unit tests and by the MCP test suite.

:class:`FakeBackend` implements the same surface as a platform backend so tests
can drive :class:`ch347.CH347`, :class:`ch347.uart.UART` and
:class:`ch347.i2c.I2C` without hardware.
"""
from __future__ import annotations

from typing import Optional

from .backend import Backend
from .device import FUNC_SPI_I2C, FUNC_UART, Device
from .errors import DeviceBusy, DeviceNotFound


class FakeSymbols:
    """Stand-in for :class:`ch347._symbols.Symbols` (only ``lib`` is used)."""

    lib = None
    platform = "fake"
    enumerator = "fake"

    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def library_info(self):  # pragma: no cover - rarely used by tests
        return b"fake"


class FakeBackend(Backend):
    """Backend with scripted UART reads and I2C responses."""

    platform = "fake"

    def __init__(self, devices: Optional[list[Device]] = None) -> None:
        super().__init__(FakeSymbols())
        self.devices = devices if devices is not None else default_devices()
        self.opened: list[str] = []
        self.closed: list[int] = []
        self.uart_bytes: list[bytes] = []
        self.uart_writes: list[bytes] = []
        self.uart_reads: list[tuple[int, int]] = []
        self.timeouts: list[tuple[int, int, int]] = []
        self.uart_settings: Optional[dict] = None
        self.i2c_mode: Optional[int] = None
        self.i2c_stretch: Optional[bool] = None
        self.i2c_log: list[tuple[int, bytes, int]] = []
        #: address -> (ack_count, data) or a list of queued responses.
        self.i2c_devices: dict[int, int] = {0x29: 0x03}
        self.i2c_script: list[tuple[int, bytes]] = []

    # -- Backend overrides -------------------------------------------------
    def init_library(self) -> None:
        return

    def enumerate_devices(self) -> list[Device]:
        return list(self.devices)

    def _open_handle(self, device: Device) -> int:
        if device.path in self.opened:
            raise DeviceBusy(f"{device.path} 已被打开")
        for existing in self.devices:
            if existing.path == device.path:
                self.opened.append(device.path)
                return len(self.opened)
        raise DeviceNotFound(device.path)

    def _close_handle(self, handle: int) -> None:
        self.closed.append(handle)

    # The vendor-bound methods are replaced with fakes.
    def set_timeout(self, handle: int, write_ms: int, read_ms: int) -> None:
        self.timeouts.append((handle, write_ms, read_ms))

    def uart_init(self, handle: int, **settings) -> None:
        self.uart_settings = settings

    def uart_write(self, handle: int, data: bytes) -> int:
        self.uart_writes.append(bytes(data))
        return len(data)

    def uart_read(self, handle: int, max_bytes: int) -> bytes:
        self.uart_reads.append((handle, max_bytes))
        if not self.uart_bytes:
            return b""
        chunk = self.uart_bytes.pop(0)
        return chunk[:max_bytes]

    def i2c_set(self, handle: int, mode: int) -> None:
        self.i2c_mode = mode

    def i2c_set_stretch(self, handle: int, enable: bool) -> None:
        self.i2c_stretch = enable

    def i2c_transfer(
        self,
        handle: int,
        write: bytes,
        read_length: int,
        *,
        pure_read: bool = False,
    ) -> tuple[int, bytes]:
        self.i2c_log.append((handle, bytes(write), read_length))
        if self.i2c_script:
            return self.i2c_script.pop(0)
        address = write[0] >> 1 if write else 0
        expected = self.i2c_devices.get(address, 0)
        if expected == 0:
            return 0, b""
        required = 1 if pure_read else len(write) + int(bool(read_length))
        if expected < required:
            return expected, b""
        data = bytes((address + index) & 0xFF for index in range(read_length)) if read_length else b""
        return expected, data


def default_devices() -> list[Device]:
    return [
        Device(
            path="fake:0",
            role="uart",
            interface_number=0,
            chip_mode=2,
            chip_type=1,
            function=FUNC_UART,
            name="CH347T.HID.UART",
            backend="fake",
        ),
        Device(
            path="fake:1",
            role="i2c",
            interface_number=1,
            chip_mode=2,
            chip_type=1,
            function=FUNC_SPI_I2C,
            name="CH347T.HID.SPII2C",
            backend="fake",
        ),
    ]


def install(fake: FakeBackend) -> FakeBackend:
    """Make :func:`ch347.open` and :func:`ch347.list_devices` use ``fake``."""
    from . import backend as backend_module

    backend_module._backend = fake
    return fake


def uninstall() -> None:
    from . import backend as backend_module

    backend_module._backend = None