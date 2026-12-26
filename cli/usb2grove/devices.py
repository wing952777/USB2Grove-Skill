"""Select a unique interface before any USB2Grove I/O."""
from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator

import ch347


def list_interfaces() -> list[dict[str, Any]]:
    return [device.as_dict() for device in ch347.list_devices()]


def write_uart(uart: ch347.UART, payload: bytes) -> int:
    written = uart.write(payload)
    if written != len(payload):
        raise ch347.TransferFailed(f"UART 只写入 {written}/{len(payload)} 字节")
    return written


def select_device(
    devices: list[dict[str, Any]],
    *,
    role: str,
    path: str | None = None,
    interface_number: int | None = None,
    path_option: str = "--path",
) -> dict[str, Any]:
    if path is not None:
        matches = [d for d in devices if d["path"] == path]
    else:
        matches = [d for d in devices if d["role"] == role]
        if interface_number is not None:
            matches = [d for d in matches if d["interface_number"] == interface_number]

    if not matches:
        target = f"{role} {path}" if path is not None else role
        raise ch347.DeviceNotFound(f"未找到 {target} 接口，请用 usb2grove list 核对路径和角色")
    if len(matches) != 1:
        paths = ", ".join(d["path"] for d in matches)
        raise ch347.CH347Error(
            f"有多个 {role} 接口，请使用 {path_option} 指定：{paths}", "AMBIGUOUS_DEVICE"
        )
    device = matches[0]
    if device["role"] != role:
        raise ch347.WrongInterface(f"{path} 的角色是 {device['role']!r}，需要 {role} 接口")
    return device


@contextmanager
def open_interface(device: dict[str, Any], timeout_ms: int) -> Iterator[ch347.CH347]:
    with ch347.open(device["path"], timeout_ms=timeout_ms) as link:
        # The SDK re-enumerates on open; the path may have been reassigned.
        if link.role != device["role"]:
            raise ch347.WrongInterface(f"{device['path']} 的接口角色已改变，请重新列举设备")
        if link.role == "i2c":
            # UART.configure applies the USB timeout; I2C.configure only sets SCL.
            link.backend.set_timeout(link.handle, timeout_ms, timeout_ms)
        yield link
