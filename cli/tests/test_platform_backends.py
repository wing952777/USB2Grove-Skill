"""Platform lifecycle regressions using vendor-call stubs, never USB hardware."""
import ctypes
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

try:
    from ch347._linux import LinuxBackend
except ImportError:  # fcntl is unavailable on Windows.
    LinuxBackend = None
from ch347._windows import INVALID_HANDLE_VALUE, WindowsBackend
from ch347.device import Device
from ch347.errors import DeviceBusy


@unittest.skipIf(LinuxBackend is None, "Linux backend requires fcntl")
class LinuxLifecycleTest(unittest.TestCase):
    def test_uart_uses_one_matching_open_close_pair(self):
        symbols = SimpleNamespace(open_device=Mock(return_value=10),
                                  uart_open=Mock(return_value=11),
                                  close_device=Mock(), uart_close=Mock())
        backend = LinuxBackend(symbols)
        handle = backend.open(Device(path="/dev/hidraw0", role="uart"))
        self.assertEqual(handle, 11)
        backend.close(handle)
        backend.close(handle)
        symbols.uart_open.assert_called_once_with(b"/dev/hidraw0")
        symbols.uart_close.assert_called_once_with(11)
        symbols.open_device.assert_not_called()
        symbols.close_device.assert_not_called()

    def test_i2c_uses_one_matching_open_close_pair(self):
        symbols = SimpleNamespace(open_device=Mock(return_value=10), uart_open=Mock(),
                                  close_device=Mock(), uart_close=Mock())
        backend = LinuxBackend(symbols)
        handle = backend.open(Device(path="/dev/hidraw1", role="i2c"))
        backend.close(handle)
        symbols.open_device.assert_called_once_with(b"/dev/hidraw1")
        symbols.close_device.assert_called_once_with(10)
        symbols.uart_open.assert_not_called()
        symbols.uart_close.assert_not_called()

    def test_failed_open_does_not_register_or_close_an_invalid_fd(self):
        for role in ("uart", "i2c"):
            with self.subTest(role=role):
                symbols = SimpleNamespace(open_device=Mock(return_value=-1),
                                          uart_open=Mock(return_value=-1),
                                          close_device=Mock(), uart_close=Mock())
                backend = LinuxBackend(symbols)
                with self.assertRaises(DeviceBusy):
                    backend.open(Device(path="/dev/hidraw0", role=role))
                self.assertEqual(backend._opened, {})
                symbols.close_device.assert_not_called()
                symbols.uart_close.assert_not_called()


def windows_stub(indices=(0,)):
    opened = set()
    calls = []

    def opener(role, index):
        calls.append(("open", role, index))
        if index not in indices or (role, index) in opened:
            return INVALID_HANDLE_VALUE
        opened.add((role, index))
        return 123

    def closer(role, index):
        calls.append(("close", role, index))
        opened.remove((role, index))
        return True

    def info(role, index, pointer):
        if (role, index) not in opened:
            raise AssertionError("GetDeviceInfor requires its matching open")
        record = pointer._obj
        record.func_type = 0 if role == "uart" else 1
        record.ch347_if_num = 0 if role == "uart" else 1
        record.chip_mode = 2
        record.device_id = b"USB\\VID_1A86&PID_55DC"
        return True

    def read(index, buffer, length):
        calls.append(("read", "uart", index))
        ctypes.memmove(buffer, b"A", 1)
        length._obj.value = 1
        return True

    lib = SimpleNamespace(
        CH347GetDeviceInfor=Mock(side_effect=lambda i, p: info("i2c", i, p)),
        CH347Uart_GetDeviceInfor=Mock(side_effect=lambda i, p: info("uart", i, p)),
        CH347Uart_SetTimeout=Mock(return_value=True),
    )
    symbols = SimpleNamespace(
        lib=lib,
        open_device=Mock(side_effect=lambda i: opener("i2c", i)),
        close_device=Mock(side_effect=lambda i: closer("i2c", i)),
        uart_open=Mock(side_effect=lambda i: opener("uart", i)),
        uart_close=Mock(side_effect=lambda i: closer("uart", i)),
        set_timeout=Mock(return_value=True),
        uart_init=Mock(return_value=True),
        uart_write=Mock(return_value=True),
        uart_read=Mock(side_effect=read),
        i2c_set=Mock(return_value=True),
    )
    return symbols, opened, calls


class WindowsLifecycleTest(unittest.TestCase):
    def test_enumerates_both_namespaces_after_open_and_preserves_gaps(self):
        symbols, opened, _ = windows_stub(indices=(1,))
        backend = WindowsBackend(symbols)
        with patch("ch347._windows.MAX_PROBE_INDEX", 3):
            devices = backend.enumerate_devices()
        self.assertEqual([(d.path, d.role) for d in devices],
                         [("win:uart:1", "uart"), ("win:i2c:1", "i2c")])
        self.assertEqual(opened, set())
        symbols.uart_close.assert_called_once_with(1)
        symbols.close_device.assert_called_once_with(1)

    def test_no_devices_returns_empty_list(self):
        symbols, _, _ = windows_stub(indices=())
        with patch("ch347._windows.MAX_PROBE_INDEX", 2):
            self.assertEqual(WindowsBackend(symbols).enumerate_devices(), [])
        symbols.uart_close.assert_not_called()
        symbols.close_device.assert_not_called()

    def test_enumeration_closes_temporary_handle_on_info_failure(self):
        symbols, opened, _ = windows_stub()
        symbols.lib.CH347Uart_GetDeviceInfor.side_effect = RuntimeError("bad info")
        with self.assertRaisesRegex(RuntimeError, "bad info"):
            WindowsBackend(symbols).enumerate_devices()
        self.assertEqual(opened, set())
        symbols.uart_close.assert_called_once_with(0)

    def test_same_index_can_be_open_in_both_namespaces(self):
        symbols, opened, calls = windows_stub()
        backend = WindowsBackend(symbols)
        uart = backend.open(Device(path="win:uart:0", role="uart"))
        i2c = backend.open(Device(path="win:i2c:0", role="i2c"))
        self.assertNotEqual(uart, i2c)
        with patch("ch347._windows.MAX_PROBE_INDEX", 1):
            self.assertEqual(len(backend.enumerate_devices()), 2)
        self.assertEqual(calls, [("open", "uart", 0), ("open", "i2c", 0)])
        backend.set_timeout(uart, 10, 20)
        backend.set_timeout(i2c, 30, 40)
        symbols.lib.CH347Uart_SetTimeout.assert_called_once_with(0, 10, 20)
        symbols.set_timeout.assert_called_once_with(0, 30, 40)
        backend.uart_init(uart, baud_rate=115200, data_bits=8, parity_code=0,
                          stop_code=0, byte_timeout=32)
        symbols.uart_init.assert_called_once_with(0, 115200, 8, 0, 0, 32)
        self.assertEqual(backend.uart_write(uart, b"A"), 1)
        self.assertEqual(symbols.uart_write.call_args.args[0], 0)
        self.assertEqual(backend.uart_read(uart, 1), b"A")
        self.assertIn(("read", "uart", 0), calls)
        backend.i2c_set(i2c, 1)
        symbols.i2c_set.assert_called_once_with(0, 1)
        backend.close(uart)
        backend.close(i2c)
        backend.close(uart)
        self.assertEqual(opened, set())
        symbols.uart_close.assert_called_once_with(0)
        symbols.close_device.assert_called_once_with(0)

    def test_invalid_handle_is_not_registered(self):
        for role in ("uart", "i2c"):
            for invalid in (None, 0, -1, INVALID_HANDLE_VALUE):
                with self.subTest(role=role, invalid=invalid):
                    symbols, _, _ = windows_stub()
                    opener = symbols.uart_open if role == "uart" else symbols.open_device
                    opener.side_effect = None
                    opener.return_value = invalid
                    backend = WindowsBackend(symbols)
                    with self.assertRaises(DeviceBusy):
                        backend.open(Device(path=f"win:{role}:0", role=role))
                    self.assertEqual(backend._opened, {})
                    symbols.uart_close.assert_not_called()
                    symbols.close_device.assert_not_called()


if __name__ == "__main__":
    unittest.main()
