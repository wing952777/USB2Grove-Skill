"""Linux backend: WCH ``libch347.so`` over ``/dev/hidraw*`` character devices.

The Linux SDK has no enumeration helper, so interfaces are discovered by
scanning ``/dev/hidraw*`` and reading the vendor/product IDs plus the physical
path through the hidraw ioctls — the same approach WCH's own
``ch347_demo.c`` uses.  A handle is a plain file descriptor.
"""
from __future__ import annotations

import fcntl
import glob
import os
import platform
import re
import struct
from typing import Optional

from .backend import Backend
from .device import (
    ALL_PRODUCT_IDS,
    FUNC_SPI_I2C,
    FUNC_UART,
    PRODUCT_CH347F,
    PRODUCT_CH347T_MODE0,
    PRODUCT_CH347T_MODE1,
    PRODUCT_CH347T_MODE2,
    PRODUCT_CH347T_MODE3,
    WCH_VENDOR_ID,
    Device,
)
from .errors import DeviceBusy

HIDRAW_DEVICE_GLOB = "/dev/hidraw*"

# struct hidraw_devinfo { __u32 bus; __s16 vendor; __s16 product; }
_HIDRAW_DEVINFO = struct.Struct("<Ihh")
_IOC_READ = 2


def _ioc(direction: int, type_char: str, number: int, size: int) -> int:
    return (direction << 30) | (size << 16) | (ord(type_char) << 8) | number


def hidraw_info_request() -> int:
    """``HIDIOCGRAWINFO`` ioctl number for the running platform word size."""
    return _ioc(_IOC_READ, "H", 0x03, _HIDRAW_DEVINFO.size)


def hidraw_name_request(length: int) -> int:
    return _ioc(_IOC_READ, "H", 0x04, length)


def hidraw_phys_request(length: int) -> int:
    return _ioc(_IOC_READ, "H", 0x05, length)


#: ``1-1.2:1.0/...`` — the trailing digit is the USB interface number.
_INTERFACE_RE = re.compile(r":\d+\.(\d+)(?:/|$)")


def _read_cstring(fd: int, request: int, length: int = 128) -> str:
    buffer = bytearray(length)
    try:
        fcntl.ioctl(fd, request, buffer, True)
    except OSError:
        return ""
    return bytes(buffer).split(b"\x00", 1)[0].decode(errors="replace")


def _role_from_phys(phys: str) -> Optional[str]:
    """Derive the CH347 function from the hidraw physical path.

    Mode 2 exposes interface 0 as UART and interface 1 as SPI/I2C.  Older
    kernels report ``.../input0`` instead of the ``:1.0`` interface suffix, so
    both spellings are handled.
    """
    match = _INTERFACE_RE.search(phys)
    if match:
        return "uart" if int(match.group(1)) == 0 else "i2c"
    if "input0" in phys:
        return "uart"
    if "input1" in phys:
        return "i2c"
    return None


def _chip_mode_for_pid(product_id: int) -> Optional[int]:
    return {
        PRODUCT_CH347T_MODE0: 0,
        PRODUCT_CH347T_MODE1: 1,
        PRODUCT_CH347T_MODE2: 2,
        PRODUCT_CH347T_MODE3: 3,
    }.get(product_id)


def _chip_type_for_pid(product_id: int) -> int:
    if product_id == PRODUCT_CH347F:
        return 2
    return 1


class LinuxBackend(Backend):
    platform = "linux"

    def enumerate_devices(self) -> list[Device]:
        devices: list[Device] = []
        for path in sorted(glob.glob(HIDRAW_DEVICE_GLOB), key=_natural_key):
            try:
                fd = os.open(path, os.O_RDWR | os.O_NONBLOCK)
            except OSError:
                continue
            try:
                devinfo = bytearray(_HIDRAW_DEVINFO.size)
                try:
                    fcntl.ioctl(fd, hidraw_info_request(), devinfo, True)
                except OSError:
                    continue
                _bus, vendor, product = _HIDRAW_DEVINFO.unpack(bytes(devinfo))
                if vendor != WCH_VENDOR_ID or product not in ALL_PRODUCT_IDS:
                    continue
                name = _read_cstring(fd, hidraw_name_request(128))
                phys = _read_cstring(fd, hidraw_phys_request(128))
                role = _role_from_phys(phys)
                devices.append(
                    Device(
                        path=path,
                        role=role,
                        vendor_id=vendor,
                        product_id=product,
                        interface_number=None if role is None else (0 if role == "uart" else 1),
                        chip_mode=_chip_mode_for_pid(product),
                        chip_type=_chip_type_for_pid(product),
                        function=FUNC_UART if role == "uart" else FUNC_SPI_I2C if role else None,
                        name=name,
                        backend="linux",
                    )
                )
            finally:
                os.close(fd)
        return devices

    def _open_handle(self, device: Device) -> int:
        opener = self.symbols.uart_open if device.role == "uart" else self.symbols.open_device
        fd = opener(device.path.encode())
        if fd < 0:
            raise DeviceBusy(_open_failure(device.path, fd))
        return fd

    def _close_handle(self, handle: int) -> None:
        if self._opened.get(handle) == "uart":
            self.symbols.uart_close(handle)
        else:
            self.symbols.close_device(handle)


def _open_failure(path: str, result: int) -> str:
    message = f"打开 {path} 失败，返回 {result}"
    if not os.access(path, os.R_OK | os.W_OK):
        return (
            f"{message}：没有 {path} 的读写权限。"
            "用 sudo，或添加 udev 规则："
            'SUBSYSTEM=="hidraw", ATTRS{idVendor}=="1a86", '
            'MODE="0666", GROUP="plugdev"'
        )
    return message


def _natural_key(path: str):
    match = re.search(r"(\d+)$", path)
    return (int(match.group(1)) if match else -1, path)


def device_glob() -> str:
    return HIDRAW_DEVICE_GLOB


def platform_machine() -> str:
    return platform.machine()
