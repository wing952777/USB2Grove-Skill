"""Tests for the shared :class:`ch347.backend.Backend` transfer bookkeeping.

These use a stubbed vendor symbol set so the ACK-arithmetic — which is identical
on all three platforms — is exercised without hardware or a real library.
"""
import ctypes
import unittest

from ch347._symbols import Symbols
from ch347.backend import Backend
from ch347.errors import CH347Error, TransferFailed


class StubLibrary:
    """Records calls and returns canned results for the symbols we need."""

    def __init__(self, transfer_result=True, acks=0):
        self.transfer_result = transfer_result
        self.acks = acks
        self.write_result = True
        self.write_length = None
        self.read_chunks: list[bytes] = []
        self.init_args = None
        self.calls: list[tuple] = []

    def get_lib_info(self):
        return b"stub"


def make_backend(*, transfer_result=True, acks=0, platform="linux") -> tuple[Backend, StubLibrary]:
    stub = StubLibrary(transfer_result=transfer_result, acks=acks)

    def open_device(handle):
        return 0

    def close_device(handle):
        return True

    def set_timeout(handle, write_ms, read_ms):
        stub.calls.append(("timeout", handle, write_ms, read_ms))
        return True

    def uart_open(handle):
        return 0

    def uart_close(handle):
        return True

    def uart_init(handle, baud, bits, parity, stop, timeout):
        stub.init_args = (handle, baud, bits, parity, stop, timeout)
        return True

    def uart_write(handle, buffer, length):
        out_length = length._obj if hasattr(length, "_obj") else length
        data = ctypes.string_at(buffer, out_length.value)
        stub.calls.append(("uart_write", handle, data))
        if not stub.write_result:
            return False
        out_length.value = len(data)
        return True

    def uart_read(handle, buffer, length):
        out_length = length._obj if hasattr(length, "_obj") else length
        chunk = stub.read_chunks.pop(0) if stub.read_chunks else b""
        ctypes.memmove(buffer, chunk, len(chunk))
        out_length.value = len(chunk)
        return True

    def i2c_set(handle, mode):
        stub.calls.append(("i2c_set", handle, mode))
        return True

    def i2c_stretch(handle, enable):
        stub.calls.append(("i2c_stretch", handle, enable))
        return True

    def i2c_transfer_retack(handle, wlen, wbuf, rlen, rbuf, ack_out):
        written = ctypes.string_at(wbuf, wlen)
        stub.calls.append(("i2c", handle, written, rlen))
        width = ctypes.sizeof(ctypes.c_void_p)
        ack_ptr = ack_out._obj if hasattr(ack_out, "_obj") else ack_out
        ctypes.cast(ack_out, ctypes.POINTER(ctypes.c_int))[0] = stub.acks
        if rlen and rbuf:
            ctypes.memset(rbuf, 0xDE, rlen)
        return stub.transfer_result

    symbols = Symbols(
        lib=StubLibrary(),
        platform=platform,
        open_device=open_device,
        close_device=close_device,
        set_timeout=set_timeout,
        uart_open=uart_open,
        uart_close=uart_close,
        uart_init=uart_init,
        uart_write=uart_write,
        uart_read=uart_read,
        i2c_set=i2c_set,
        i2c_set_stretch=i2c_stretch,
        i2c_transfer_retack=i2c_transfer_retack,
        library_info=stub.get_lib_info,
        enumerator="stub",
    )
    return Backend(symbols), stub


class UARTTransportTest(unittest.TestCase):
    def test_uart_init_forwards_raw_framing(self):
        backend, stub = make_backend()
        backend.uart_init(7, baud_rate=115200, data_bits=8, parity_code=0,
                          stop_code=0, byte_timeout=32)
        self.assertEqual(stub.init_args, (7, 115200, 8, 0, 0, 32))

    def test_uart_write_chunks_large_payloads(self):
        backend, stub = make_backend()
        payload = bytes(range(256)) * 40  # 10240 bytes -> 3 chunks
        written = backend.uart_write(1, payload)
        self.assertEqual(written, len(payload))
        chunks = [call[2] for call in stub.calls if call[0] == "uart_write"]
        self.assertEqual([len(chunk) for chunk in chunks], [4096, 4096, 2048])
        self.assertEqual(b"".join(chunks), payload)

    def test_uart_write_reports_library_failure(self):
        backend, stub = make_backend()
        stub.write_result = False
        with self.assertRaises(CH347Error):
            backend.uart_write(1, b"\x00\x01")

    def test_uart_read_stops_at_first_empty_read(self):
        backend, stub = make_backend()
        stub.read_chunks = [b"\x01\x02", b"\x03"]
        self.assertEqual(backend.uart_read(1, 4096), b"\x01\x02\x03")

    def test_uart_read_returns_empty_when_quiet(self):
        backend, _ = make_backend()
        self.assertEqual(backend.uart_read(1, 4096), b"")


class I2CTransportTest(unittest.TestCase):
    def test_probe_ack_returns_data_free_success(self):
        backend, stub = make_backend(acks=1)
        acks, data = backend.i2c_transfer(1, bytes([0x29 << 1]), 0)
        self.assertEqual((acks, data), (1, b""))
        self.assertEqual(stub.calls[-1], ("i2c", 1, bytes([0x29 << 1]), 0))

    def test_write_read_requires_two_plus_write_acks(self):
        backend, stub = make_backend(acks=3)
        acks, data = backend.i2c_transfer(1, bytes([0x29 << 1, 0x00]), 2)
        self.assertEqual(acks, 3)
        self.assertEqual(data, b"\xDE\xDE")

    def test_pure_read_requires_single_address_ack(self):
        backend, stub = make_backend(acks=1)
        acks, data = backend.i2c_transfer(1, bytes([(0x29 << 1) | 1]), 1, pure_read=True)
        self.assertEqual((acks, data), (1, b"\xDE"))

    def test_pure_read_must_be_flagged(self):
        """Without ``pure_read`` a one-byte read buffer is treated as a write."""
        backend, stub = make_backend(acks=1)
        acks, data = backend.i2c_transfer(1, bytes([(0x29 << 1) | 1]), 1)
        self.assertEqual((acks, data), (1, b""))

    def test_short_ack_discards_buffer(self):
        backend, stub = make_backend(acks=1)
        acks, data = backend.i2c_transfer(1, bytes([0x29 << 1, 0x00]), 2)
        self.assertEqual(acks, 1)
        self.assertEqual(data, b"")

    def test_no_ack_returns_zero_and_no_error(self):
        backend, stub = make_backend(transfer_result=False, acks=0)
        self.assertEqual(backend.i2c_transfer(1, bytes([0x40 << 1]), 2), (0, b""))

    def test_partial_ack_raises(self):
        backend, stub = make_backend(transfer_result=False, acks=2)
        with self.assertRaises(TransferFailed):
            backend.i2c_transfer(1, bytes([0x29 << 1, 0x00]), 2)

    def test_windows_wide_ack_pointer(self):
        backend, stub = make_backend(acks=4, platform="windows")
        acks, data = backend.i2c_transfer(1, bytes([0x29 << 1, 0x00]), 2)
        self.assertEqual(acks, 4)
        self.assertEqual(data, b"\xDE\xDE")


class SetTimeoutTest(unittest.TestCase):
    def test_timeout_failure_is_reported(self):
        backend, stub = make_backend()

        def failing(handle, write_ms, read_ms):
            return False

        backend.symbols = backend.symbols.__class__(
            **{**backend.symbols.__dict__, "set_timeout": failing}
        )
        with self.assertRaises(CH347Error):
            backend.set_timeout(1, 100, 100)


if __name__ == "__main__":
    unittest.main()