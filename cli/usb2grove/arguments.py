"""Command grammar and validation, independent of device availability."""
from __future__ import annotations

import argparse

import ch347
from ch347.i2c import MAX_TRANSFER
from ch347.uart import VALID_DATA_BITS

from . import production


class Parser(argparse.ArgumentParser):
    def __init__(self, **kwargs):
        super().__init__(allow_abbrev=False, **kwargs)
        # Subparsers must not overwrite a flag already parsed by their parent.
        self.add_argument("--json", action="store_true", default=argparse.SUPPRESS,
                          help="以 JSON 输出；monitor 每个数据块一行")

    def error(self, message):
        raise ch347.InvalidArgument(f"{self.prog}: {message}（用 {self.prog} --help 查看用法）")


def integer(low: int, high: int):
    def parse(value: str) -> int:
        try:
            number = int(value, 16 if value.lower().startswith("0x") else 10)
        except ValueError:
            raise argparse.ArgumentTypeError("请使用十进制整数或 0x 开头的十六进制数") from None
        if not low <= number <= high:
            raise argparse.ArgumentTypeError(f"数值必须在 {low}..{high} 范围内")
        return number
    return parse


def hex_bytes(value: str) -> bytes:
    try:
        parts = [part[2:] if part.lower().startswith("0x") else part for part in value.split()]
        if parts and all(parts):
            return bytes.fromhex(" ".join(parts))
    except ValueError:
        pass
    raise argparse.ArgumentTypeError('需要完整的十六进制字节，例如 A0FF 或 "A0 FF"')


def _connection(parser: Parser) -> None:
    parser.add_argument("--path", help="list 列出的接口路径；同类接口唯一时可省略")
    parser.add_argument("--timeout-ms", type=integer(1, 60000), default=2000,
                        help="单次 USB 读写超时，默认 2000 ms")


def _i2c(parser: Parser) -> None:
    commands = parser.add_subparsers(dest="action", required=True)
    scan = commands.add_parser("scan", help="扫描应答地址，默认 0x08..0x77")
    scan.add_argument("--first", type=integer(0, 0x7F), default=0x08)
    scan.add_argument("--last", type=integer(0, 0x7F), default=0x77)
    probe = commands.add_parser("probe", help="探测一个地址")
    read = commands.add_parser("read", help="从 8 位寄存器读取数据")
    write = commands.add_parser("write", help="向 8 位寄存器写入 HEX 数据")
    xfer = commands.add_parser("xfer", help="原始读、写或先写后读（重复起始）")
    for cmd in (scan, probe, read, write, xfer):
        _connection(cmd)
        cmd.add_argument("--speed", type=int, choices=ch347.SUPPORTED_SPEEDS,
                         default=100_000, help="SCL 速率，默认 100000 Hz")
        cmd.add_argument("--clock-stretch", action="store_true", help="启用时钟拉伸")
        if cmd is not scan:
            cmd.add_argument("address", type=integer(0, 0x7F), help="7 位地址，如 0x29")
    for cmd in (read, write):
        cmd.add_argument("register", type=integer(0, 0xFF), help="寄存器地址，如 0x00")
    read.add_argument("length", nargs="?", type=integer(1, MAX_TRANSFER), default=1,
                      help="读取字节数，默认 1")
    write.add_argument("data", type=hex_bytes, metavar="HEX", help='例如 FF 或 "01 FF"')
    xfer.add_argument("--write", type=hex_bytes, metavar="HEX", default=b"", help="发送字节，不含地址")
    xfer.add_argument("--read", type=integer(1, MAX_TRANSFER), default=0, help="读取字节数")


def _uart(parser: Parser) -> None:
    commands = parser.add_subparsers(dest="action", required=True)
    send = commands.add_parser("send", help="发送 UTF-8 文本或 HEX 字节")
    read = commands.add_parser("read", help="读取一批串口数据")
    xfer = commands.add_parser("xfer", help="在同一连接内发送并读取响应")
    monitor = commands.add_parser("monitor", help="监听串口，Ctrl+C 停止")
    for cmd in (send, read, xfer, monitor):
        _connection(cmd)
        cmd.add_argument("--baud", type=integer(1200, 7_500_000), default=115_200,
                         help="波特率，默认 115200")
        cmd.add_argument("--bits", type=int, choices=VALID_DATA_BITS, default=8)
        cmd.add_argument("--parity", choices=ch347.PARITY_CODES, default="none")
        cmd.add_argument("--stop", type=float, choices=ch347.STOP_CODES, default=1)
        cmd.add_argument("--byte-timeout", type=integer(0, 255), default=32,
                         help="接收打包超时，单位 100 µs，默认 32")
        if cmd is not send:
            cmd.add_argument("--max-bytes", type=integer(1, 65536), default=4096,
                             help="每次最多接收的字节数，默认 4096")
    for cmd in (send, xfer):
        group = cmd.add_mutually_exclusive_group(required=True)
        group.add_argument("text", nargs="?", help="按 UTF-8 发送，不自动追加换行")
        group.add_argument("--hex", dest="payload", metavar="HEX", type=hex_bytes,
                           help='改发十六进制字节，如 "EF 01"')
    monitor.add_argument("--hex", action="store_true", help="以 HEX 显示，默认 UTF-8")
    monitor.add_argument("--duration-ms", type=integer(1, 86_400_000), help="限定监听时长（毫秒）")


def build_parser() -> Parser:
    parser = Parser(prog="usb2grove", description="USB2Grove · CH347T I²C / UART 调试与产测")
    parser.add_argument("--version", action="version", version=f"%(prog)s {ch347.__version__}")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="列出接口及其角色")
    doctor = commands.add_parser("doctor", help="检查运行环境与 USB 接口；不扫描或收发模块数据")
    device_check = doctor.add_mutually_exclusive_group()
    device_check.add_argument("--no-device", action="store_true", help="只检查环境和库，不枚举硬件")
    device_check.add_argument("--require-device", action="store_true", help="没有模式 2 的双接口时返回失败")
    info = commands.add_parser("info", help="显示平台、厂商库及接口详情")
    info.add_argument("--path", help="只显示指定接口")
    _i2c(commands.add_parser("i2c", help="扫描、读写寄存器或执行原始事务"))
    _uart(commands.add_parser("uart", help="收发数据或监听串口"))
    production.add_arguments(commands.add_parser("test", help="产测：I²C 扫描和 Fingerprint2 固件查询"))
    return parser
