"""USB2Grove CLI: one transaction per invocation, except for UART monitoring."""
from __future__ import annotations

import argparse
import codecs
import json
import sys
import time

import ch347
from ch347.i2c import MAX_TRANSFER

from . import doctor, production
from .arguments import build_parser
from .devices import list_interfaces, open_interface, select_device, write_uart


def _discover(args: argparse.Namespace) -> tuple[dict, str]:
    devices = list_interfaces()
    detailed = args.command == "info"
    if detailed and args.path is not None:
        devices = [d for d in devices if d["path"] == args.path]
        if not devices:
            raise ch347.DeviceNotFound(f"未找到接口 {args.path}，请用 usb2grove list 核对路径")
    result = {"devices": devices, "count": len(devices)}
    lines = []
    if detailed:
        library = ch347.library_info()
        result.update(library=library, sdk_version=ch347.__version__)
        lines.extend([
            f"CH347 SDK {ch347.__version__} · {library['platform']} {library['machine']} · "
            f"Python {library['python']}",
            f"WCH: {library['path']} ({library['version'] or '版本未知'})",
        ])
    for device in devices:
        lines.append(f"{device['path']}  {device['role'] or '?'}  "
                     f"interface={device['interface_number']}  {device['chip_name']}")
        if detailed:
            lines.append(f"  {device['vendor_id']:04X}:{device['product_id']:04X}  "
                         f"mode={device['chip_mode']}  {device['name']}")
    if not devices:
        lines.append("未检测到 CH347 接口")
    return result, "\n".join(lines)


def _i2c(args: argparse.Namespace) -> tuple[dict, str]:
    write = b""
    read = 0
    if args.action == "scan":
        if args.first > args.last:
            raise ch347.InvalidArgument("--first 不能大于 --last")
    elif args.action == "read":
        write, read = bytes([args.register]), args.length
    elif args.action == "write":
        write = bytes([args.register]) + args.data
    elif args.action == "xfer":
        write, read = args.write, args.read
        if not write and not read:
            raise ch347.InvalidArgument("xfer 需要 --write 或 --read；探测地址请用 probe")
    if len(write) > MAX_TRANSFER:
        raise ch347.InvalidArgument(f"I²C 写入最多 {MAX_TRANSFER} 字节（含寄存器地址）")

    device = select_device(list_interfaces(), role="i2c", path=args.path)
    with open_interface(device, args.timeout_ms) as link:
        bus = link.i2c
        settings = bus.configure(speed=args.speed, clock_stretch=args.clock_stretch)
        result = {"path": device["path"], **settings}
        if args.action == "scan":
            found = bus.scan(first=args.first, last=args.last)
            addresses = [f"0x{address:02X}" for address in found]
            result.update(addresses=addresses, count=len(addresses))
            return result, f"{device['path']} · I²C {args.speed} Hz: " + (", ".join(addresses) or "无应答地址")
        acks, data = bus.transfer(args.address, write=write, read=read)

    address = f"0x{args.address:02X}"
    required = 1 + len(write) + int(bool(write and read))
    if not acks:
        raise ch347.CH347Error(f"{address} 未应答", "I2C_NACK")
    if acks < required or len(data) != read:
        raise ch347.TransferFailed(
            f"{address} 传输不完整：ACK {acks}/{required}，读取 {len(data)}/{read} 字节"
        )
    result.update(address=address, ack=True, ack_count=acks,
                  write_hex=write.hex(" ").upper(), read_hex=data.hex(" ").upper())
    detail = result["read_hex"] if read else f"ACK ({acks})"
    return result, f"{address}: {detail}"


def _received(data: bytes) -> dict:
    return {"bytes_read": len(data), "read_hex": data.hex(" ").upper()}


def _monitor(uart: ch347.UART, args: argparse.Namespace, path: str) -> None:
    deadline = time.monotonic() + args.duration_ms / 1000 if args.duration_ms else None
    decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
    while True:
        timeout = args.timeout_ms
        if deadline is not None:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            timeout = min(timeout, max(1, int(remaining * 1000)))
        data = uart.read(timeout=timeout, max_bytes=args.max_bytes)
        if not data:
            # Some backends return immediately when idle.
            time.sleep(0.01)
        elif args.json:
            print(json.dumps({"ok": True, "path": path, **_received(data)}), flush=True)
        elif args.hex:
            print(data.hex(" ").upper(), flush=True)
        else:
            print(decoder.decode(data), end="", flush=True)
    if not args.json and not args.hex:
        print(decoder.decode(b"", final=True), end="", flush=True)


def _uart(args: argparse.Namespace) -> tuple[dict, str] | None:
    payload = b""
    if args.action in ("send", "xfer"):
        payload = args.payload if args.payload is not None else args.text.encode("utf-8")
        if not payload:
            raise ch347.InvalidArgument("发送内容不能为空")
    device = select_device(list_interfaces(), role="uart", path=args.path)
    with open_interface(device, args.timeout_ms) as link:
        uart = link.uart
        settings = uart.configure(baud=args.baud, bits=args.bits, parity=args.parity,
                                  stop=args.stop, byte_timeout=args.byte_timeout)
        if args.action == "monitor":
            _monitor(uart, args, device["path"])
            return None

        result = {"path": device["path"], **settings}
        lines = []
        if payload:
            written = write_uart(uart, payload)
            result.update(bytes_written=written, write_hex=payload.hex(" ").upper())
            lines.append(f"TX ({written}): {result['write_hex']}")
        if args.action != "send":
            data = uart.read(timeout=args.timeout_ms, max_bytes=args.max_bytes)
            if not data:
                prefix = f"已发送 {len(payload)} 字节，" if payload else ""
                raise ch347.CH347Error(f"{prefix}UART 未收到数据", "UART_TIMEOUT")
            result.update(_received(data))
            lines.append(f"RX ({len(data)}): {result['read_hex']}")
        return result, "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    # JSON and diagnostic text use UTF-8 even when a Windows pipe defaults to
    # an ANSI code page. Test/caller-provided StringIO streams need no change.
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="backslashreplace")
    argv = sys.argv[1:] if argv is None else argv
    # Keep parse failures machine readable, too. Tokens after -- are literal text.
    as_json = "--json" in argv[:argv.index("--")] if "--" in argv else "--json" in argv
    try:
        args = build_parser().parse_args(argv)
        args.json = as_json
        handlers = {"list": _discover, "info": _discover, "doctor": doctor.run, "i2c": _i2c,
                    "uart": _uart, "test": production.run}
        output = handlers[args.command](args)
        if output is None:  # monitor writes its own stream
            return 0
        result, text = output
        ok = result.get("ok", result.get("passed", True))
        print(json.dumps({"ok": ok, **result}, ensure_ascii=False) if as_json else text)
        return 0 if ok else (2 if args.command == "doctor" else 1)
    except KeyboardInterrupt:
        return 130
    except BrokenPipeError:
        return 1
    except (ch347.CH347Error, OSError) as exc:
        code = exc.code if isinstance(exc, ch347.CH347Error) else "OS_ERROR"
        if as_json:
            print(json.dumps({"ok": False, "error": {"code": code, "message": str(exc)}},
                             ensure_ascii=False))
        else:
            print(f"{code}: {exc}", file=sys.stderr)
        return 1 if code in ("I2C_NACK", "UART_TIMEOUT", "TRANSFER_FAILED") else 2
