"""I2C channel bound to an opened CH347 interface."""
from __future__ import annotations

import threading
from .errors import InvalidArgument, NotConfigured

#: ``CH347I2C_Set`` mode bits (bit0..2 select the SCL rate).
I2C_CLOCK_MODES = {
    20_000: 0,
    50_000: 4,
    100_000: 1,
    200_000: 5,
    400_000: 2,
    750_000: 3,
    1_000_000: 6,
}
SUPPORTED_SPEEDS = tuple(sorted(I2C_CLOCK_MODES))
MAX_TRANSFER = 4096


class I2C:
    """CH347 two-wire interface.

    ``transfer()`` follows the vendor convention: the first byte of the write
    buffer is the address byte with its R/W bit.  For a pure read the read bit
    is set, for a register read the address byte uses write mode and the read
    is issued with a repeated START.

    The returned ACK count is the number of ACKed bytes: ``1`` for an address
    probe, ``1 + len(write)`` for a plain write, ``2 + len(write)`` when a write
    is followed by a read.  A count below that means the device did not answer
    and the read buffer is discarded.
    """

    def __init__(self, session) -> None:
        self._session = session
        self._lock = threading.RLock()
        self.settings: dict = {}
        self.configured = False

    def configure(self, speed: int = 100_000, *, clock_stretch: bool = False) -> dict:
        if speed not in I2C_CLOCK_MODES:
            raise InvalidArgument(
                "I2C 速率必须是 " + "、".join(str(rate) for rate in SUPPORTED_SPEEDS)
            )
        backend = self._session.backend
        with self._lock:
            backend.i2c_set(self._session.handle, I2C_CLOCK_MODES[speed])
            # Clock stretch is off in the chip's power-on state; only touch that
            # register when the caller asks for it.  The macOS library returns
            # false for a redundant "disable" call right after CH347I2C_Set.
            if clock_stretch:
                backend.i2c_set_stretch(self._session.handle, True)
        self.configured = True
        self.settings = {"speed": speed, "clock_stretch": bool(clock_stretch)}
        return dict(self.settings)

    def transfer(
        self,
        address: int,
        *,
        write: bytes = b"",
        read: int = 0,
    ) -> tuple[int, bytes]:
        """Run one transaction and return ``(ack_count, data)``.

        ``data`` is empty when the device did not ACK every expected byte, so a
        probe against an absent address yields ``(0, b"")`` instead of stale
        buffer contents.
        """
        if not self.configured:
            raise NotConfigured()
        if not 0 <= address <= 0x7F:
            raise InvalidArgument("I2C 地址必须在 0x00..0x7F 范围内")
        if not 0 <= read <= MAX_TRANSFER:
            raise InvalidArgument(f"I2C 读取长度必须在 0..{MAX_TRANSFER} 范围内")
        payload = bytes(write)
        if len(payload) > MAX_TRANSFER:
            raise InvalidArgument(f"I2C 写入长度必须在 0..{MAX_TRANSFER} 范围内")

        if read and not payload:
            stream = bytes(((address << 1) | 1,))
        elif payload:
            stream = bytes(((address << 1),)) + payload
        else:
            stream = bytes(((address << 1),))

        backend = self._session.backend
        with self._lock:
            return backend.i2c_transfer(
                self._session.handle,
                stream,
                int(read),
                pure_read=bool(read and not payload),
            )

    def probe(self, address: int) -> bool:
        """Return ``True`` when ``address`` acknowledges its address byte."""
        acks, _ = self.transfer(address)
        return acks >= 1

    def scan(self, *, first: int = 0x08, last: int = 0x77) -> list[int]:
        """Probe the reserved 7-bit range and return every ACKed address."""
        if not 0 <= first <= last <= 0x7F:
            raise InvalidArgument("扫描范围必须在 0x00..0x7F 内且 first <= last")
        return [address for address in range(first, last + 1) if self.probe(address)]

    # -- register helpers --------------------------------------------------
    def read_register(self, address: int, register: int, length: int = 1) -> bytes:
        """Read ``length`` bytes starting at ``register``."""
        if not 0 <= register <= 0xFF:
            raise InvalidArgument("寄存器地址必须在 0x00..0xFF 范围内")
        acks, data = self.transfer(address, write=bytes((register,)), read=length)
        if len(data) != length:
            raise InvalidArgument(
                f"I2C 读寄存器失败：期望 {length} 字节，收到 {len(data)} 字节（ACK={acks}）"
            )
        return data

    def write_register(self, address: int, register: int, data: bytes = b"") -> int:
        """Write ``data`` (or just the register pointer) and return the ACK count."""
        if not 0 <= register <= 0xFF:
            raise InvalidArgument("寄存器地址必须在 0x00..0xFF 范围内")
        acks, _ = self.transfer(address, write=bytes((register,)) + bytes(data))
        return acks