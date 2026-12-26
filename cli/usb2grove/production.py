"""USB2Grove production test for the CH347T I2C and UART Grove ports.

Both ports are driven through the :mod:`ch347` package, which wraps the WCH
vendor library on each platform (see ``python/ch347``).

* I2C: configure the CH347 I2C interface and scan 0x08..0x77 for ACKs.
* UART: configure 115200 8N1, query the M5Unit-Fingerprint2 firmware (0xD7),
  activate on demand (0xD4) and validate the returned packet
  (``EF 01`` header, length, checksum and confirmation code).

The script does not require the MCP stdio server or the web workbench.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import asdict, dataclass
from typing import Any, Iterable, Optional

import ch347

from .devices import list_interfaces, open_interface, select_device, write_uart


DEFAULT_ADDRESS = 0xFFFFFFFF
FINGERPRINT_START_CODE = b"\xEF\x01"
FINGERPRINT_PACKET_ACK = 0x07
FINGERPRINT_PACKET_COMMAND = 0x01
FINGERPRINT_ACTIVATE = 0xD4
FINGERPRINT_GET_FIRMWARE_VERSION = 0xD7
CONFIRMATION_OK = 0x00
CONFIRMATION_MODULE_NOT_ACTIVE = 0xFE


class TestSetupError(ch347.InvalidArgument):
    """Raised when the test cannot be started with the selected interfaces."""


@dataclass
class TestResult:
    name: str
    passed: bool
    detail: str
    elapsed_ms: int
    data: dict[str, Any] | None = None


def _hex(data: bytes) -> str:
    return data.hex(" ").upper()


def _parse_int(value: str, name: str) -> int:
    try:
        return int(value, 0)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"{name} 必须是整数或 0x 开头的十六进制数") from exc


def _device_label(device: dict[str, Any]) -> str:
    return (
        f"interface={device.get('interface_number')!r}, "
        f"role={device.get('role')!r}, path={device.get('path')!r}"
    )


def build_fingerprint_packet(
    address: int = DEFAULT_ADDRESS, command: int = FINGERPRINT_GET_FIRMWARE_VERSION
) -> bytes:
    """Build a Fingerprint2 command packet using the M5Stack packet format."""
    if not 0 <= address <= 0xFFFFFFFF:
        raise ValueError("指纹模块地址必须在 0x00000000..0xFFFFFFFF 范围内")
    if not 0 <= command <= 0xFF:
        raise ValueError("指纹命令码必须在 0x00..0xFF 范围内")

    packet_type = FINGERPRINT_PACKET_COMMAND
    data_length = 3  # one command byte plus the two-byte checksum
    checksum = (packet_type + data_length + command) & 0xFFFF
    return (
        FINGERPRINT_START_CODE
        + address.to_bytes(4, "big")
        + bytes((packet_type,))
        + data_length.to_bytes(2, "big")
        + bytes((command,))
        + checksum.to_bytes(2, "big")
    )


def parse_fingerprint_packet(packet: bytes) -> dict[str, Any]:
    """Validate and decode one M5Unit-Fingerprint2 packet."""
    if len(packet) < 9:
        raise ValueError("指纹响应短于最小包头")
    if packet[:2] != FINGERPRINT_START_CODE:
        raise ValueError(f"指纹响应起始码错误: {_hex(packet[:2])}")

    address = int.from_bytes(packet[2:6], "big")
    packet_type = packet[6]
    data_length = int.from_bytes(packet[7:9], "big")
    if data_length < 2:
        raise ValueError("指纹响应包长度字段无效")

    total_length = 9 + data_length
    if len(packet) < total_length:
        raise ValueError(f"指纹响应不完整: 需要 {total_length} 字节，收到 {len(packet)} 字节")
    if len(packet) > total_length:
        raise ValueError(f"指纹响应包含多余数据: 期望 {total_length} 字节，收到 {len(packet)} 字节")

    payload = packet[9:total_length - 2]
    received_checksum = int.from_bytes(packet[total_length - 2:total_length], "big")
    calculated_checksum = (packet_type + data_length + sum(payload)) & 0xFFFF
    if received_checksum != calculated_checksum:
        raise ValueError(
            f"指纹响应校验和错误: 期望 0x{calculated_checksum:04X}，收到 0x{received_checksum:04X}"
        )

    return {
        "address": f"0x{address:08X}",
        "packet_type": packet_type,
        "data_hex": _hex(payload),
        "confirmation_code": payload[0] if payload else None,
        "raw_hex": _hex(packet),
    }


def extract_fingerprint_packet(buffer: bytes) -> tuple[dict[str, Any] | None, bytes]:
    """Extract the first complete fingerprint packet from a byte buffer."""
    start = buffer.find(FINGERPRINT_START_CODE)
    if start < 0:
        return None, buffer[-1:] if buffer.endswith(b"\xEF") else b""
    buffer = buffer[start:]
    if len(buffer) < 9:
        return None, buffer
    data_length = int.from_bytes(buffer[7:9], "big")
    total_length = 9 + data_length
    if len(buffer) < total_length:
        return None, buffer
    packet = buffer[:total_length]
    return parse_fingerprint_packet(packet), buffer[total_length:]


def run_i2c_test(
    device: dict[str, Any],
    *,
    speed: int,
    timeout_ms: int,
    expected_address: int | None,
) -> TestResult:
    started = time.monotonic()
    try:
        with open_interface(device, timeout_ms) as link:
            link.i2c.configure(speed=speed)
            addresses = link.i2c.scan()
        passed = bool(addresses) and (expected_address is None or expected_address in addresses)
        address_text = ", ".join(f"0x{address:02X}" for address in addresses) or "无"
        if expected_address is not None and expected_address not in addresses:
            detail = f"I2C 扫描到 {address_text}，未发现期望地址 0x{expected_address:02X}"
        elif passed:
            detail = f"I2C 扫描到设备: {address_text}"
        else:
            detail = "I2C 扫描未发现设备"
        return TestResult(
            "I2C",
            passed,
            detail,
            int((time.monotonic() - started) * 1000),
            {"addresses": [f"0x{address:02X}" for address in addresses], "speed": speed},
        )
    except Exception as exc:
        return TestResult(
            "I2C",
            False,
            f"I2C 测试异常: {exc}",
            int((time.monotonic() - started) * 1000),
            {"error": type(exc).__name__},
        )


def _read_until_packet(
    uart: ch347.UART,
    *,
    timeout_ms: int,
) -> tuple[dict[str, Any] | None, bytes]:
    """Collect UART bytes until a full fingerprint packet is parsed."""
    rx = bytearray()
    deadline = time.monotonic() + timeout_ms / 1000
    while time.monotonic() < deadline:
        chunk = uart.read(timeout=max(1, int((deadline - time.monotonic()) * 1000)))
        if not chunk:
            break
        rx.extend(chunk)
        parsed, remainder = extract_fingerprint_packet(bytes(rx))
        if parsed is not None:
            return parsed, bytes(remainder)
        rx = bytearray(remainder or rx)
    return None, bytes(rx)


def drain_uart(uart: ch347.UART, duration_ms: int = 150) -> bytes:
    """Discard stale UART bytes before starting the fingerprint transaction."""
    drained = bytearray()
    deadline = time.monotonic() + duration_ms / 1000
    while time.monotonic() < deadline:
        remaining = max(1, int((deadline - time.monotonic()) * 1000))
        chunk = uart.read(timeout=min(80, remaining))
        if not chunk:
            break
        drained.extend(chunk)
    return bytes(drained)


def fingerprint_transaction(
    uart: ch347.UART,
    *,
    address: int,
    command: int,
    timeout_ms: int,
) -> tuple[dict[str, Any], bytes, dict[str, Any] | None]:
    """Send ``command`` and return ``(ack_packet, command_packet, activation)``.

    While the internal sensor sleeps, ordinary commands are answered with
    confirmation code 0xFE ("fingerprint module not activated").  In that case
    ``0xD4`` is sent to wake it and the command is repeated once, keeping the
    happy path free of extra round trips.
    """
    def exchange(packet: bytes) -> dict[str, Any]:
        write_uart(uart, packet)
        response, rx = _read_until_packet(uart, timeout_ms=timeout_ms)
        if response is None:
            raise ch347.TransferFailed(
                f"Fingerprint2 未在 {timeout_ms} ms 内返回完整响应，"
                f"TX={_hex(packet)}，RX={_hex(rx) or '无'}"
            )
        if response["packet_type"] != FINGERPRINT_PACKET_ACK:
            raise ch347.TransferFailed(f"收到非 ACK 指纹包：{response['raw_hex']}")
        if response["confirmation_code"] is None:
            raise ch347.TransferFailed(f"Fingerprint2 响应缺少确认码：{response['raw_hex']}")
        return response

    command_packet = build_fingerprint_packet(address, command)
    response = exchange(command_packet)
    activation = None
    if (response["confirmation_code"] == CONFIRMATION_MODULE_NOT_ACTIVE
            and command != FINGERPRINT_ACTIVATE):
        activation = exchange(build_fingerprint_packet(address, FINGERPRINT_ACTIVATE))
        if activation["confirmation_code"] != CONFIRMATION_OK:
            raise ch347.TransferFailed(f"Fingerprint2 激活失败：{activation['raw_hex']}")
        response = exchange(command_packet)
    return response, command_packet, activation


def run_uart_test(
    device: dict[str, Any],
    *,
    address: int,
    command: int,
    timeout_ms: int,
    byte_timeout: int,
) -> TestResult:
    started = time.monotonic()
    try:
        with open_interface(device, timeout_ms) as link:
            uart = link.uart
            uart.configure(baud=115_200, bits=8, stop=1, parity="none",
                           byte_timeout=byte_timeout)
            stale = drain_uart(uart)
            response, command_packet, activation = fingerprint_transaction(
                uart, address=address, command=command, timeout_ms=timeout_ms
            )
        confirmation = response["confirmation_code"]
        response_data = bytes.fromhex(response["data_hex"])
        data = {
            "command_hex": _hex(command_packet),
            "response": response,
            "stale_rx_hex": _hex(stale),
            "activation": activation,
        }
        passed = confirmation == CONFIRMATION_OK
        detail = f"Fingerprint2 确认码 0x{confirmation:02X}，响应: {response['raw_hex']}"
        if command == FINGERPRINT_GET_FIRMWARE_VERSION:
            passed = passed and len(response_data) >= 2
            if passed:
                data["firmware_version"] = f"0x{response_data[1]:02X}"
                detail = f"Fingerprint2 STM32 固件版本 {data['firmware_version']}，响应: {response['raw_hex']}"
            else:
                detail = f"固件版本命令返回异常：{detail}"
        return TestResult(
            "UART",
            passed,
            detail,
            int((time.monotonic() - started) * 1000),
            data,
        )
    except Exception as exc:
        return TestResult(
            "UART",
            False,
            f"UART 测试异常: {exc}",
            int((time.monotonic() - started) * 1000),
            {"error": type(exc).__name__},
        )


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--i2c-path", help="I2C 接口 path，优先级高于 --i2c-interface")
    parser.add_argument("--uart-path", help="UART 接口 path，优先级高于 --uart-interface")
    parser.add_argument("--i2c-interface", type=int, default=1, help="I2C 接口号，默认 1")
    parser.add_argument("--uart-interface", type=int, default=0, help="UART 接口号，默认 0")
    parser.add_argument(
        "--i2c-speed", type=int, default=100_000, choices=ch347.SUPPORTED_SPEEDS
    )
    parser.add_argument(
        "--i2c-address",
        type=lambda value: _parse_int(value, "I2C 地址"),
        help="期望扫到的 7 位地址，例如 0x29",
    )
    parser.add_argument(
        "--fp-address",
        type=lambda value: _parse_int(value, "指纹模块地址"),
        default=DEFAULT_ADDRESS,
    )
    parser.add_argument(
        "--fp-command",
        type=lambda value: _parse_int(value, "指纹命令码"),
        default=FINGERPRINT_GET_FIRMWARE_VERSION,
        help="指纹命令码，默认 0xD7 获取 STM32 固件版本",
    )
    parser.add_argument(
        "--timeout-ms", type=int, default=2000, help="单次 I2C/UART 操作超时时间，默认 2000 ms"
    )
    parser.add_argument(
        "--byte-timeout", type=int, default=32, help="CH347T UART 接收打包超时，默认 32"
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="USB2Grove I2C 扫描 + M5Unit-Fingerprint2 UART 自动测试（WCH 厂商库后端）"
    )
    add_arguments(parser)
    parser.add_argument("--list-devices", action="store_true", help="只列出当前 CH347 接口")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出结果")
    return parser


def _validate_args(args: argparse.Namespace) -> None:
    if not 0 <= args.i2c_interface <= 255 or not 0 <= args.uart_interface <= 255:
        raise TestSetupError("接口号必须在 0..255 范围内")
    if not 0 <= args.fp_address <= 0xFFFFFFFF:
        raise TestSetupError("--fp-address 必须在 0x00000000..0xFFFFFFFF 范围内")
    if not 0 <= args.fp_command <= 0xFF:
        raise TestSetupError("--fp-command 必须在 0x00..0xFF 范围内")
    if args.i2c_address is not None and not 0x08 <= args.i2c_address <= 0x77:
        raise TestSetupError("--i2c-address 必须在 0x08..0x77 范围内")
    if not 1 <= args.timeout_ms <= 60_000:
        raise TestSetupError("--timeout-ms 必须在 1..60000 范围内")
    if not 0 <= args.byte_timeout <= 255:
        raise TestSetupError("--byte-timeout 必须在 0..255 范围内")


def format_text_report(
    results: Iterable[TestResult],
    devices: list[dict[str, Any]],
    selected: dict[str, dict[str, Any]] | None = None,
) -> str:
    lines = ["USB2Grove 自动测试（WCH 厂商库后端）", "检测到 CH347 接口:"]
    for device in devices:
        lines.append(f"  - {_device_label(device)}")
    if selected:
        lines.append(
            "接口映射: "
            f"I2C={_device_label(selected['i2c'])}，"
            f"UART={_device_label(selected['uart'])}"
        )
    lines.append("")
    for result in results:
        status = "PASS" if result.passed else "FAIL"
        lines.append(f"[{status}] {result.name} · {result.detail} · {result.elapsed_ms} ms")
    lines.append("")
    lines.append("RESULT: " + ("PASS" if all(result.passed for result in results) else "FAIL"))
    return "\n".join(lines)


def run(args: argparse.Namespace) -> tuple[dict[str, Any], str]:
    """Run the same fixture checks for the CLI and legacy script."""
    _validate_args(args)
    devices = list_interfaces()
    if not devices:
        raise ch347.DeviceNotFound("未检测到 CH347 接口")

    i2c_device = select_device(
        devices, role="i2c", path=args.i2c_path,
        interface_number=args.i2c_interface, path_option="--i2c-path",
    )
    uart_device = select_device(
        devices, role="uart", path=args.uart_path,
        interface_number=args.uart_interface, path_option="--uart-path",
    )
    if i2c_device["path"] == uart_device["path"]:
        raise TestSetupError("I2C 和 UART 不能选择同一个接口")

    results = [
        run_i2c_test(
            i2c_device, speed=args.i2c_speed, timeout_ms=args.timeout_ms,
            expected_address=args.i2c_address,
        ),
        run_uart_test(
            uart_device, address=args.fp_address, command=args.fp_command,
            timeout_ms=args.timeout_ms, byte_timeout=args.byte_timeout,
        ),
    ]
    selected = {"i2c": i2c_device, "uart": uart_device}
    payload = {
        "passed": all(result.passed for result in results),
        "backend": "vendor-lib",
        "devices": devices,
        "interfaces": selected,
        "results": [asdict(result) for result in results],
    }
    return payload, format_text_report(results, devices, selected)


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.list_devices:
            _validate_args(args)
            print(
                json.dumps(
                    {
                        "devices": list_interfaces(),
                        "backend": "vendor-lib",
                        "library": ch347.library_info(),
                        "vendor_id": ch347.WCH_VENDOR_ID,
                        "product_id": ch347.PRODUCT_CH347T_MODE2,
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 0
        payload, text = run(args)
        if args.json:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print(text)
        return 0 if payload["passed"] else 1
    except (ch347.CH347Error, OSError) as exc:
        if args.json:
            # The original auto_test.py grouped device selection failures under
            # TestSetupError. Only the new CLI uses the finer-grained codes.
            error_code = type(exc).__name__
            if isinstance(exc, ch347.CH347Error) and exc.code in (
                "DEVICE_NOT_FOUND", "AMBIGUOUS_DEVICE", "WRONG_INTERFACE"
            ):
                error_code = "TestSetupError"
            print(
                json.dumps(
                    {"passed": False, "error": str(exc), "error_code": error_code},
                    ensure_ascii=False,
                    indent=2,
                )
            )
        else:
            print(f"SETUP ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
