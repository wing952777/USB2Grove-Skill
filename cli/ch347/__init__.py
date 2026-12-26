"""Cross-platform Python wrapper for the WCH CH347 vendor libraries.

The package drives the CH347T/F through the official WCH SDK on each platform
instead of re-implementing the HID report protocol:

======  ==========================================================
macOS   ``libch347.dylib`` linked locally from the official SDK's static library
Linux   ``libch347.so`` from the Linux SDK (``/dev/hidraw*`` handles)
Windows ``CH347DLL.DLL`` / ``CH347DLLA64.DLL`` (device index handles)
======  ==========================================================

Typical use::

    import ch347

    for device in ch347.list_devices():
        print(device.path, device.role, device.chip_name)

    with ch347.open("/dev/hidraw1") as link:
        link.i2c.configure(speed=100_000)
        print([hex(address) for address in link.i2c.scan()])

Override the library path with the ``CH347_LIB`` environment variable when a
different SDK build is required.
"""
from __future__ import annotations

from .errors import (
    CH347Error,
    DeviceBusy,
    DeviceNotFound,
    InvalidArgument,
    LibraryNotFound,
    NotConfigured,
    NotSupported,
    TransferFailed,
    WrongInterface,
)
from ._library import library_info, platform_key
from .backend import get_backend, reset_backend
from .device import (
    ALL_PRODUCT_IDS,
    CHIP_CH347T,
    FUNC_SPI_I2C,
    FUNC_UART,
    PRODUCT_CH347T_MODE2,
    WCH_VENDOR_ID,
    Device,
)
from .i2c import I2C, I2C_CLOCK_MODES, SUPPORTED_SPEEDS
from .session import CH347, list_devices, open_all, open  # noqa: A004 - public name
from .uart import PARITY_CODES, STOP_CODES, UART

__version__ = "0.1.0"

__all__ = [
    "ALL_PRODUCT_IDS",
    "CH347",
    "CH347Error",
    "CHIP_CH347T",
    "Device",
    "DeviceBusy",
    "DeviceNotFound",
    "FUNC_SPI_I2C",
    "FUNC_UART",
    "I2C",
    "I2C_CLOCK_MODES",
    "InvalidArgument",
    "LibraryNotFound",
    "NotConfigured",
    "NotSupported",
    "PARITY_CODES",
    "PRODUCT_CH347T_MODE2",
    "STOP_CODES",
    "SUPPORTED_SPEEDS",
    "TransferFailed",
    "UART",
    "WCH_VENDOR_ID",
    "WrongInterface",
    "get_backend",
    "library_info",
    "list_devices",
    "open",
    "open_all",
    "platform_key",
    "reset_backend",
]
