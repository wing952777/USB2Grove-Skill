"""Windows backend: WCH ``CH347DLL`` / ``CH347DLLA64.DLL``.

Windows has separate zero-based ``ULONG`` index spaces for UART and SPI/I2C.
Each interface is opened before calling its matching GetDeviceInfor function,
as in the WCH SDK demos and its ``CH347DLL.H`` header.

Mode 2 (the USB2Grove default) is HID and needs no vendor driver; modes 1 and 3
require installing WCH's ``SETUP.exe`` first, which creates the ``CH341WDM``
device nodes the DLL enumerates.
"""
from __future__ import annotations

import ctypes
from .backend import Backend
from .device import (
    ALL_PRODUCT_IDS,
    FUNC_SPI_I2C,
    FUNC_UART,
    PRODUCT_CH347F,
    WCH_VENDOR_ID,
    Device,
)
from .errors import CH347Error, DeviceBusy, DeviceNotFound

#: ``MAX_PATH`` used by ``DevicePath`` in the vendor header.
MAX_PATH = 260
#: Upper bound when probing indices; the DLL itself caps the list at 32 devices.
MAX_PROBE_INDEX = 64
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
# Internal handles must distinguish UART index 0 from SPI/I2C index 0.
_UART_HANDLE_BASE = MAX_PROBE_INDEX

class DeviceInfo(ctypes.Structure):
    """Packed ``mDeviceInforS`` (Microsoft Windows ABI)."""

    _pack_ = 1
    _fields_ = [
        ("index", ctypes.c_ubyte),
        ("device_path", ctypes.c_ubyte * MAX_PATH),
        ("usb_class", ctypes.c_ubyte),
        ("func_type", ctypes.c_ubyte),
        ("device_id", ctypes.c_char * 64),
        ("chip_mode", ctypes.c_ubyte),
        ("dev_handle", ctypes.c_void_p),
        ("bulk_out_endp_max_size", ctypes.c_ushort),
        ("bulk_in_endp_max_size", ctypes.c_ushort),
        ("usb_speed_type", ctypes.c_ubyte),
        ("ch347_if_num", ctypes.c_ubyte),
        ("data_up_endp", ctypes.c_ubyte),
        ("data_dn_endp", ctypes.c_ubyte),
        ("product_string", ctypes.c_char * 64),
        ("manufacturer_string", ctypes.c_char * 64),
        ("write_timeout", ctypes.c_uint32),
        ("read_timeout", ctypes.c_uint32),
        ("func_desc", ctypes.c_char * 64),
        ("firmware_version", ctypes.c_ubyte),
    ]

    def path_text(self) -> str:
        return bytes(self.device_path).split(b"\x00", 1)[0].decode(errors="replace")

    def product_text(self) -> str:
        return self.product_string.split(b"\x00", 1)[0].decode(errors="replace")

    def manufacturer_text(self) -> str:
        return self.manufacturer_string.split(b"\x00", 1)[0].decode(errors="replace")

    def device_id_text(self) -> str:
        return self.device_id.split(b"\x00", 1)[0].decode(errors="replace")


class WindowsBackend(Backend):
    platform = "windows"

    def enumerate_devices(self) -> list[Device]:
        devices: list[Device] = []
        for role, function, opener, closer, info_name in (
            ("uart", FUNC_UART, self.symbols.uart_open, self.symbols.uart_close,
             "CH347Uart_GetDeviceInfor"),
            ("i2c", FUNC_SPI_I2C, self.symbols.open_device, self.symbols.close_device,
             "CH347GetDeviceInfor"),
        ):
            get_info = self._function(info_name, [ctypes.c_uint32, ctypes.POINTER(DeviceInfo)])
            for index in range(MAX_PROBE_INDEX):
                token = _handle_token(role, index)
                already_open = token in self._opened
                if not already_open and _invalid_handle(opener(index)):
                    # Indices can have gaps, including occupied interfaces.
                    continue
                try:
                    info = DeviceInfo()
                    if not get_info(index, ctypes.byref(info)) or info.func_type != function:
                        continue
                    vendor_id, product_id = _ids_from_device_id(info.device_id_text())
                    if vendor_id not in (0, WCH_VENDOR_ID):
                        continue
                    if product_id and product_id not in ALL_PRODUCT_IDS:
                        continue
                    devices.append(Device(
                        path=f"win:{role}:{index}",
                        role=role,
                        vendor_id=vendor_id or WCH_VENDOR_ID,
                        product_id=product_id,
                        interface_number=info.ch347_if_num,
                        chip_mode=info.chip_mode,
                        chip_type=_chip_type_for(product_id),
                        function=info.func_type,
                        name=info.product_text() or info.func_desc.split(b"\x00", 1)[0].decode(errors="replace"),
                        backend="windows",
                    ))
                finally:
                    if not already_open:
                        closer(index)
        return devices

    def _function(self, name: str, argtypes):
        function = getattr(self.symbols.lib, name, None)
        if function is None:
            raise CH347Error(f"CH347DLL 缺少 {name}")
        function.argtypes = argtypes
        function.restype = ctypes.c_bool
        return function

    def _open_handle(self, device: Device) -> int:
        role, index = _parse_interface_path(device.path)
        if role != device.role:
            raise DeviceNotFound(f"Windows 接口路径与角色不符: {device.path}")
        token = _handle_token(role, index)
        if token in self._opened:
            raise DeviceBusy(f"接口已经打开: {device.path}")
        opener = self.symbols.uart_open if role == "uart" else self.symbols.open_device
        if _invalid_handle(opener(index)):
            raise DeviceBusy(
                f"打开 {device.path} 失败：接口可能已被其他程序占用，"
                "或模式 1/3 尚未安装 WCH 驱动"
            )
        return token

    def _close_handle(self, handle: int) -> None:
        if self._opened.get(handle) == "uart":
            self.symbols.uart_close(handle - _UART_HANDLE_BASE)
        else:
            self.symbols.close_device(handle)

    def set_timeout(self, handle: int, write_ms: int, read_ms: int) -> None:
        if self._opened.get(handle) == "uart":
            setter = self._function("CH347Uart_SetTimeout", [ctypes.c_uint32] * 3)
            if not setter(handle - _UART_HANDLE_BASE, int(write_ms), int(read_ms)):
                raise CH347Error("设置 UART USB 超时失败")
        else:
            super().set_timeout(handle, write_ms, read_ms)

    def uart_init(self, handle: int, **settings) -> None:
        super().uart_init(handle - _UART_HANDLE_BASE, **settings)

    def uart_write(self, handle: int, data: bytes) -> int:
        return super().uart_write(handle - _UART_HANDLE_BASE, data)

    def uart_read(self, handle: int, max_bytes: int) -> bytes:
        return super().uart_read(handle - _UART_HANDLE_BASE, max_bytes)


def _invalid_handle(handle) -> bool:
    return handle is None or handle in (0, -1, INVALID_HANDLE_VALUE)


def _handle_token(role: str, index: int) -> int:
    return index + (_UART_HANDLE_BASE if role == "uart" else 0)


def _parse_interface_path(path: str) -> tuple[str, int]:
    parts = path.split(":")
    if len(parts) != 3 or parts[0] != "win" or parts[1] not in ("uart", "i2c"):
        raise DeviceNotFound(
            f"无效的 Windows 接口标识: {path}；先用 list 获取 win:uart:N 或 win:i2c:N"
        )
    try:
        index = int(parts[2])
    except ValueError as exc:
        raise DeviceNotFound(f"无效的 Windows 设备标识: {path}") from exc
    if not 0 <= index < MAX_PROBE_INDEX:
        raise DeviceNotFound(f"Windows 设备序号超出范围: {index}")
    return parts[1], index


def _parse_path(path: str) -> int:
    return _parse_interface_path(path)[1]


def _ids_from_device_id(text: str) -> tuple[int, int]:
    """Extract VID/PID from a ``USB\\VID_1A86&PID_55DC&MI_01`` style string."""
    vendor = product = 0
    upper = text.upper()
    for token, target in (("VID_", "v"), ("PID_", "p")):
        start = upper.find(token)
        if start >= 0 and len(upper) >= start + 8:
            try:
                value = int(upper[start + 4:start + 8], 16)
            except ValueError:
                continue
            if target == "v":
                vendor = value
            else:
                product = value
    return vendor, product


def _chip_type_for(product_id: int) -> int:
    return 2 if product_id == PRODUCT_CH347F else 1


def device_info_size() -> int:
    """Expose the packed struct size for layout tests."""
    return ctypes.sizeof(DeviceInfo)
