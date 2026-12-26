"""UART channel bound to an opened CH347 interface."""
from __future__ import annotations

import threading
from typing import Optional

from .errors import InvalidArgument, NotConfigured

PARITY_CODES = {"none": 0, "odd": 1, "even": 2, "mark": 3, "space": 4}
STOP_CODES = {1: 0, 1.0: 0, 1.5: 1, 2: 2}
VALID_DATA_BITS = (5, 6, 7, 8)


class UART:
    """UART1 of the CH347.

    ``read()`` blocks for roughly one ``byte_timeout`` packaging period
    (100 µs units, so 32 ≈ 3.2 ms of idle detection) plus USB latency; on macOS
    the observed minimum is about 0.5 s.  One call returns everything the chip
    has buffered, so polling costs a single wait per call.
    """

    def __init__(self, session) -> None:
        self._session = session
        self._lock = threading.RLock()
        self.settings: dict = {}
        self.configured = False

    # -- configuration -----------------------------------------------------
    def configure(
        self,
        *,
        baud: int = 115_200,
        bits: int = 8,
        parity: str = "none",
        stop: float = 1,
        byte_timeout: int = 32,
    ) -> dict:
        """Configure framing.  ``byte_timeout`` is in 100 µs units (0..255)."""
        if not 1200 <= baud <= 7_500_000:
            raise InvalidArgument("波特率必须在 1200..7500000 范围内")
        if bits not in VALID_DATA_BITS:
            raise InvalidArgument("数据位必须是 5、6、7 或 8")
        parity_code = PARITY_CODES.get(str(parity).lower())
        if parity_code is None:
            raise InvalidArgument("校验位必须是 none/odd/even/mark/space")
        stop_code = STOP_CODES.get(float(stop) if isinstance(stop, (int, float)) else stop)
        if stop_code is None:
            raise InvalidArgument("停止位必须是 1、1.5 或 2")
        if not 0 <= byte_timeout <= 255:
            raise InvalidArgument("byte_timeout 必须在 0..255 范围内")

        backend = self._session.backend
        with self._lock:
            backend.uart_init(
                self._session.handle,
                baud_rate=baud,
                data_bits=bits,
                parity_code=parity_code,
                stop_code=stop_code,
                byte_timeout=byte_timeout,
            )
            backend.set_timeout(self._session.handle, self._session.timeout_ms,
                                self._session.timeout_ms)
        self.configured = True
        self.settings = {
            "baud": baud,
            "bits": bits,
            "parity": parity,
            "stop": stop,
            "byte_timeout": byte_timeout,
        }
        return dict(self.settings)

    # -- data --------------------------------------------------------------
    def write(self, data: bytes) -> int:
        """Send ``data`` and return the number of bytes the library accepted."""
        if not self.configured:
            raise NotConfigured()
        backend = self._session.backend
        with self._lock:
            return backend.uart_write(self._session.handle, bytes(data))

    def read(self, *, timeout: Optional[int] = None, max_bytes: int = 4096) -> bytes:
        """Read buffered bytes.

        ``timeout`` is the USB read timeout in milliseconds; the chip's own
        ``byte_timeout`` packaging timer still dominates the wall-clock cost.
        Returns ``b""`` when the interface is quiet.
        """
        if not self.configured:
            raise NotConfigured()
        if max_bytes < 1:
            raise InvalidArgument("max_bytes 必须为正数")
        backend = self._session.backend
        effective = self._session.timeout_ms if timeout is None else int(timeout)
        effective = max(1, min(60_000, effective))
        with self._lock:
            backend.set_timeout(self._session.handle, effective, effective)
            return backend.uart_read(self._session.handle, int(max_bytes))