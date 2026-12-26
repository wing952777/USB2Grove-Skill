"""macOS backend: WCH ``libch347.dylib`` through IOHIDManager.

The macOS library opens a composite HID device and addresses interfaces with a
``uint32_t`` device handle obtained from ``CH34xGetDeviceList``.  ``DEV_LIST``
is a fixed array of 32 packed ``DEV_OBJ`` records followed by the device count.
"""
from __future__ import annotations

import ctypes
from .backend import Backend
from .device import (
    FUNC_SPI_I2C,
    FUNC_UART,
    WCH_VENDOR_ID,
    Device,
)
from .errors import DeviceBusy, DeviceNotFound, CH347Error

#: ``CH347_MAX_NUMBER`` from Constant.h.
MAX_DEVICES = 32
#: ``sizeof(DEV_OBJ)`` in the packed vendor header (verified on macOS 15/arm64).
DEV_OBJ_SIZE = 232
#: ``sizeof(DEV_LIST)`` = 32 packed records + a ``uint8_t`` count (padded to 8).
DEV_LIST_SIZE = DEV_OBJ_SIZE * MAX_DEVICES + 8


class _DeviceObject(ctypes.Structure):
    """Packed ``DEV_OBJ`` from Constant.h."""

    _pack_ = 1
    _fields_ = [
        ("dev_handle", ctypes.c_uint32),
        ("location_id", ctypes.c_uint32),
        ("dev_name", ctypes.c_char * 200),
        ("dev_func", ctypes.c_int),
        ("interface_num", ctypes.c_uint32),
        ("chip_type", ctypes.c_int),
        ("ch347t_mode", ctypes.c_int),
        ("vendor_id", ctypes.c_uint32),
        ("product_id", ctypes.c_uint32),
    ]


class DarwinBackend(Backend):
    platform = "darwin"

    def init_library(self) -> None:
        lib = self.symbols.lib
        result = lib.CH34xInit(None, None)
        # 0 = initialised, 1 = already initialised.
        if result not in (0, 1):
            raise CH347Error(f"CH34xInit 失败，返回 {result}")

    def enumerate_devices(self) -> list[Device]:
        lib = self.symbols.lib
        buffer = ctypes.create_string_buffer(DEV_LIST_SIZE)
        # The library returns -1 when nothing is plugged in; that is an empty
        # list, not a failure.  Real errors show up as stray device handles.
        result = lib.CH34xGetDeviceList(ctypes.byref(buffer))
        if result not in (0, -1):
            raise CH347Error(f"CH34xGetDeviceList 失败，返回 {result}")

        devices: list[Device] = []
        for index in range(MAX_DEVICES):
            offset = index * DEV_OBJ_SIZE
            obj = _DeviceObject.from_buffer_copy(buffer.raw[offset:offset + DEV_OBJ_SIZE])
            if obj.dev_handle == 0:
                continue
            if obj.vendor_id not in (0, WCH_VENDOR_ID):
                continue
            devices.append(
                Device(
                    path=f"mac:{obj.dev_handle:08X}",
                    role="uart" if obj.dev_func == FUNC_UART else "i2c"
                    if obj.dev_func == FUNC_SPI_I2C else None,
                    vendor_id=obj.vendor_id or WCH_VENDOR_ID,
                    product_id=obj.product_id,
                    interface_number=obj.interface_num,
                    chip_mode=obj.ch347t_mode,
                    chip_type=obj.chip_type,
                    function=obj.dev_func,
                    name=obj.dev_name.decode(errors="replace").rstrip("\x00"),
                    backend="darwin",
                )
            )
        return devices

    def _open_handle(self, device: Device) -> int:
        handle = _parse_path(device.path)
        if self.symbols.open_device(handle) < 0:
            raise DeviceBusy(
                f"CH347OpenDevice({handle:#010x}) 失败：接口可能已被网页工作台或其他程序占用"
            )
        if device.role == "uart":
            result = self.symbols.uart_open(handle)
            if result < 0:
                self.symbols.close_device(handle)
                raise CH347Error(f"CH347Uart_Open 失败，返回 {result}")
        return handle

    def _close_handle(self, handle: int) -> None:
        if self._opened.get(handle) == "uart":
            self.symbols.uart_close(handle)
        self.symbols.close_device(handle)


def _parse_path(path: str) -> int:
    if not path.startswith("mac:"):
        raise DeviceNotFound(f"不是 macOS 设备标识: {path}")
    try:
        return int(path[4:], 16)
    except ValueError as exc:
        raise DeviceNotFound(f"无效的 macOS 设备标识: {path}") from exc


def device_object_size() -> int:
    """Expose the struct size for layout tests."""
    return ctypes.sizeof(_DeviceObject)