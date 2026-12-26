"""Backend-agnostic vendor-library symbol declarations.

The three WCH SDKs expose the same UART/I2C entry points with different handle
types and, in a few places, different spellings:

======================  =================  ===============  =====================
Concept                 macOS              Linux            Windows
======================  =================  ===============  =====================
device handle           ``uint32_t``       ``int fd``       ``ULONG`` index
open                    ``CH347OpenDevice`` ``CH347OpenDevice(path)`` ``CH347OpenDevice(index)``
open UART               ``CH347Uart_Open``  ``CH347Uart_Open(path)`` ``CH347Uart_Open(index)``
I2C transfer            ``StreamI2C_RetAck`` ``StreamI2C_RetAck`` ``StreamI2C_RetACK``
I2C ACK out-param       ``int *``           ``int *``        ``ULONG *``
======================  =================  ===============  =====================

:func:`declare` installs the correct ``argtypes``/``restype`` on a loaded
library and returns a :class:`Symbols` record with the resolved callables, so
backend code never has to probe attribute names itself.
"""
from __future__ import annotations

import ctypes
from dataclasses import dataclass
from typing import Any, Callable

_BOOL = ctypes.c_bool
_INT = ctypes.c_int
_U8 = ctypes.c_uint8
_U32 = ctypes.c_uint32
_VOID_P = ctypes.c_void_p


@dataclass(frozen=True)
class Symbols:
    """Resolved entry points for one loaded vendor library."""

    lib: ctypes.CDLL
    platform: str
    open_device: Callable[..., Any]
    close_device: Callable[..., Any]
    set_timeout: Callable[..., Any]
    uart_open: Callable[..., Any]
    uart_close: Callable[..., Any]
    uart_init: Callable[..., Any]
    uart_write: Callable[..., Any]
    uart_read: Callable[..., Any]
    i2c_set: Callable[..., Any]
    i2c_set_stretch: Callable[..., Any]
    i2c_transfer_retack: Callable[..., Any]
    library_info: Callable[..., Any]
    enumerator: str


def _get(lib: ctypes.CDLL, *names: str):
    for name in names:
        fn = getattr(lib, name, None)
        if fn is not None:
            return fn
    raise AttributeError(f"厂商库缺少符号 {names[0]}")


def _declare_macos(lib: ctypes.CDLL) -> Symbols:
    handle = _U32

    lib.CH34xInit.argtypes = [_VOID_P, _VOID_P]
    lib.CH34xInit.restype = _INT

    lib.CH34xGetDeviceList.argtypes = [_VOID_P]
    lib.CH34xGetDeviceList.restype = _INT

    open_device = lib.CH347OpenDevice
    open_device.argtypes = [handle]
    open_device.restype = _INT

    close_device = lib.CH347CloseDevice
    close_device.argtypes = [handle]
    close_device.restype = None

    set_timeout = lib.CH34xSetTimeout
    set_timeout.argtypes = [handle, _U32, _U32]
    set_timeout.restype = _BOOL

    uart_open = lib.CH347Uart_Open
    uart_open.argtypes = [handle]
    uart_open.restype = _INT

    uart_close = lib.CH347Uart_Close
    uart_close.argtypes = [handle]
    uart_close.restype = None

    uart_init = lib.CH347Uart_Init
    uart_init.argtypes = [handle, _INT, _U8, _U8, _U8, _U8]
    uart_init.restype = _BOOL

    uart_write = lib.CH347Uart_Write
    uart_write.argtypes = [handle, _VOID_P, ctypes.POINTER(_U32)]
    uart_write.restype = _BOOL

    uart_read = lib.CH347Uart_Read
    uart_read.argtypes = [handle, _VOID_P, ctypes.POINTER(_U32)]
    uart_read.restype = _BOOL

    i2c_set = lib.CH347I2C_Set
    i2c_set.argtypes = [handle, _INT]
    i2c_set.restype = _BOOL

    i2c_set_stretch = lib.CH347I2C_SetStretch
    i2c_set_stretch.argtypes = [handle, _BOOL]
    i2c_set_stretch.restype = _BOOL

    i2c_transfer_retack = lib.CH347StreamI2C_RetAck
    i2c_transfer_retack.argtypes = [
        handle, _INT, _VOID_P, _INT, _VOID_P, ctypes.POINTER(_INT)
    ]
    i2c_transfer_retack.restype = _BOOL

    library_info = lib.CH347GetLibInfo
    library_info.argtypes = []
    library_info.restype = ctypes.c_char_p

    return Symbols(
        lib=lib,
        platform="darwin",
        open_device=open_device,
        close_device=close_device,
        set_timeout=set_timeout,
        uart_open=uart_open,
        uart_close=uart_close,
        uart_init=uart_init,
        uart_write=uart_write,
        uart_read=uart_read,
        i2c_set=i2c_set,
        i2c_set_stretch=i2c_set_stretch,
        i2c_transfer_retack=i2c_transfer_retack,
        library_info=library_info,
        enumerator="CH34xGetDeviceList",
    )


def _declare_linux(lib: ctypes.CDLL) -> Symbols:
    fd = _INT

    open_device = lib.CH347OpenDevice
    open_device.argtypes = [ctypes.c_char_p]
    open_device.restype = _INT

    close_device = lib.CH347CloseDevice
    close_device.argtypes = [fd]
    close_device.restype = _BOOL

    set_timeout = lib.CH34xSetTimeout
    set_timeout.argtypes = [fd, _U32, _U32]
    set_timeout.restype = _BOOL

    uart_open = lib.CH347Uart_Open
    uart_open.argtypes = [ctypes.c_char_p]
    uart_open.restype = _INT

    uart_close = lib.CH347Uart_Close
    uart_close.argtypes = [fd]
    uart_close.restype = _BOOL

    uart_init = lib.CH347Uart_Init
    uart_init.argtypes = [fd, _INT, _U8, _U8, _U8, _U8]
    uart_init.restype = _BOOL

    uart_write = lib.CH347Uart_Write
    uart_write.argtypes = [fd, _VOID_P, ctypes.POINTER(_U32)]
    uart_write.restype = _BOOL

    uart_read = lib.CH347Uart_Read
    uart_read.argtypes = [fd, _VOID_P, ctypes.POINTER(_U32)]
    uart_read.restype = _BOOL

    i2c_set = lib.CH347I2C_Set
    i2c_set.argtypes = [fd, _INT]
    i2c_set.restype = _BOOL

    i2c_set_stretch = lib.CH347I2C_SetStretch
    i2c_set_stretch.argtypes = [fd, _BOOL]
    i2c_set_stretch.restype = _BOOL

    i2c_transfer_retack = lib.CH347StreamI2C_RetAck
    i2c_transfer_retack.argtypes = [
        fd, _INT, _VOID_P, _INT, _VOID_P, ctypes.POINTER(_INT)
    ]
    i2c_transfer_retack.restype = _BOOL

    library_info = _get(lib, "CH347GetLibInfo", "CH346GetLibInfo")
    library_info.argtypes = []
    library_info.restype = ctypes.c_char_p

    return Symbols(
        lib=lib,
        platform="linux",
        open_device=open_device,
        close_device=close_device,
        set_timeout=set_timeout,
        uart_open=uart_open,
        uart_close=uart_close,
        uart_init=uart_init,
        uart_write=uart_write,
        uart_read=uart_read,
        i2c_set=i2c_set,
        i2c_set_stretch=i2c_set_stretch,
        i2c_transfer_retack=i2c_transfer_retack,
        library_info=library_info,
        enumerator="devices",
    )


def _declare_windows(lib: ctypes.CDLL) -> Symbols:
    index = _U32

    # Validate discovery and UART-specific timeout exports during environment
    # checks too, before a caller attempts to enumerate or configure hardware.
    # The backend supplies its packed DeviceInfo pointer type at call time.
    for name in ("CH347GetDeviceInfor", "CH347Uart_GetDeviceInfor"):
        get_info = _get(lib, name)
        get_info.argtypes = [index, _VOID_P]
        get_info.restype = _BOOL
    uart_timeout = _get(lib, "CH347Uart_SetTimeout")
    uart_timeout.argtypes = [index, _U32, _U32]
    uart_timeout.restype = _BOOL

    open_device = lib.CH347OpenDevice
    open_device.argtypes = [index]
    open_device.restype = ctypes.c_void_p  # HANDLE

    close_device = lib.CH347CloseDevice
    close_device.argtypes = [index]
    close_device.restype = _BOOL

    set_timeout = lib.CH347SetTimeout
    set_timeout.argtypes = [index, _U32, _U32]
    set_timeout.restype = _BOOL

    uart_open = lib.CH347Uart_Open
    uart_open.argtypes = [index]
    uart_open.restype = ctypes.c_void_p

    uart_close = lib.CH347Uart_Close
    uart_close.argtypes = [index]
    uart_close.restype = _BOOL

    uart_init = lib.CH347Uart_Init
    uart_init.argtypes = [index, _U32, _U8, _U8, _U8, _U8]
    uart_init.restype = _BOOL

    uart_write = lib.CH347Uart_Write
    uart_write.argtypes = [index, _VOID_P, ctypes.POINTER(_U32)]
    uart_write.restype = _BOOL

    uart_read = lib.CH347Uart_Read
    uart_read.argtypes = [index, _VOID_P, ctypes.POINTER(_U32)]
    uart_read.restype = _BOOL

    i2c_set = lib.CH347I2C_Set
    i2c_set.argtypes = [index, _U32]
    i2c_set.restype = _BOOL

    i2c_set_stretch = lib.CH347I2C_SetStretch
    i2c_set_stretch.argtypes = [index, _BOOL]
    i2c_set_stretch.restype = _BOOL

    # Windows spells the ACK counter with a capital K and uses ULONG*.
    i2c_transfer_retack = _get(lib, "CH347StreamI2C_RetACK", "CH347StreamI2C_RetAck")
    i2c_transfer_retack.argtypes = [
        index, _U32, _VOID_P, _U32, _VOID_P, ctypes.POINTER(_U32)
    ]
    i2c_transfer_retack.restype = _BOOL

    library_info = getattr(lib, "CH347GetLibInfo", None)
    if library_info is not None:
        library_info.argtypes = []
        library_info.restype = ctypes.c_char_p
    else:
        library_info = None

    return Symbols(
        lib=lib,
        platform="windows",
        open_device=open_device,
        close_device=close_device,
        set_timeout=set_timeout,
        uart_open=uart_open,
        uart_close=uart_close,
        uart_init=uart_init,
        uart_write=uart_write,
        uart_read=uart_read,
        i2c_set=i2c_set,
        i2c_set_stretch=i2c_set_stretch,
        i2c_transfer_retack=i2c_transfer_retack,
        library_info=library_info,
        enumerator="CH347GetDeviceInfor",
    )


_DECLARERS = {
    "darwin": _declare_macos,
    "linux": _declare_linux,
    "windows": _declare_windows,
}


def declare(lib: ctypes.CDLL, platform: str) -> Symbols:
    """Install signatures on ``lib`` and return the resolved symbols."""
    try:
        declarer = _DECLARERS[platform]
    except KeyError as exc:
        raise ValueError(f"unknown platform {platform!r}") from exc
    return declarer(lib)
