"""Command-line self-check: ``python -m ch347``.

Prints the selected vendor library, enumerates interfaces, then optionally runs
one I2C scan and one UART echo so the installation can be verified on a target
machine without writing any code.
"""
from __future__ import annotations

import argparse
import json
import time
from typing import Optional

from . import CH347Error, list_devices, library_info, open, platform_key


def _hexdump(data: bytes, limit: int = 64) -> str:
    text = data[:limit].hex(" ").upper()
    return text + (" …" if len(data) > limit else "")


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m ch347",
        description="检查 ch347 包能否在本机加载厂商库并访问设备",
    )
    parser.add_argument("--json", action="store_true", help="以 JSON 输出")
    parser.add_argument("--i2c-address", type=lambda v: int(v, 0),
                        help="额外读取该 7 位地址（例如 0x29）")
    parser.add_argument("--uart-echo", metavar="HEX",
                        help="向 UART 写入这些十六进制字节并打印响应")
    parser.add_argument("--timeout-ms", type=int, default=1500, help="UART 读取超时")
    args = parser.parse_args(argv)

    report: dict = {"platform": platform_key(), "ok": False}
    try:
        report["library"] = library_info()
        devices = list_devices()
        report["devices"] = [device.as_dict() for device in devices]
        report["device_count"] = len(devices)

        i2c_device = next((d for d in devices if d.role == "i2c"), None)
        uart_device = next((d for d in devices if d.role == "uart"), None)

        if i2c_device is not None:
            with open(i2c_device.path) as link:
                link.i2c.configure(speed=100_000)
                found = link.i2c.scan()
                report["i2c"] = {"path": i2c_device.path,
                                 "scan": [f"0x{a:02X}" for a in found]}
                if args.i2c_address is not None:
                    address = args.i2c_address
                    acks, data = link.i2c.transfer(address, write=b"\x00", read=1)
                    report["i2c"]["read"] = {
                        "address": f"0x{address:02X}",
                        "acks": acks,
                        "data": _hexdump(data),
                    }

        if uart_device is not None and args.uart_echo:
            payload = bytes.fromhex(args.uart_echo.replace(" ", ""))
            with open(uart_device.path) as link:
                link.uart.configure(baud=115_200)
                link.uart.read(timeout=200)  # drain
                written = link.uart.write(payload)
                started = time.monotonic()
                response = link.uart.read(timeout=args.timeout_ms)
                report["uart"] = {
                    "path": uart_device.path,
                    "tx": _hexdump(payload),
                    "bytes_written": written,
                    "rx": _hexdump(response),
                    "elapsed_ms": int((time.monotonic() - started) * 1000),
                }
        report["ok"] = True
    except CH347Error as exc:
        report["error"] = {"code": exc.code, "message": str(exc)}
    except OSError as exc:
        report["error"] = {"code": "OS_ERROR", "message": str(exc)}

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"platform   : {report['platform']}")
        lib = report.get("library") or {}
        print(f"library    : {lib.get('path')}  ({lib.get('version')})")
        print(f"python     : {lib.get('python')} / {lib.get('machine')}")
        for device in report.get("devices", []):
            print(
                f"device     : {device['path']}  role={device['role']} "
                f"interface={device['interface_number']} mode={device['chip_mode']} "
                f"{device['chip_name']}  {device['name']}"
            )
        if "i2c" in report:
            print(f"i2c scan   : {report['i2c']['scan']}")
            if "read" in report["i2c"]:
                read = report["i2c"]["read"]
                print(f"i2c read   : {read['address']} acks={read['acks']} data={read['data'] or '-'}")
        if "uart" in report:
            uart = report["uart"]
            print(f"uart tx    : {uart['tx']}")
            print(f"uart rx    : {uart['rx'] or '-'}  ({uart['elapsed_ms']} ms)")
        if "error" in report:
            print(f"error      : {report['error']['code']}: {report['error']['message']}")
        print(f"result     : {'OK' if report['ok'] else 'FAILED'}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())