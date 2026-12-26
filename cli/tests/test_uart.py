"""UART channel behaviour against the fake backend."""
import unittest

import ch347
from ch347.errors import InvalidArgument, NotConfigured, WrongInterface

from _support import FakeBackendTestCase


class UARTSessionTest(FakeBackendTestCase):
    def test_open_uart_device_exposes_uart_channel(self):
        link = ch347.open("fake:0")
        self.assertEqual(link.role, "uart")
        self.assertIs(link.uart.__class__, ch347.UART)
        with self.assertRaises(WrongInterface):
            _ = link.i2c
        link.close()

    def test_close_is_idempotent_and_recorded(self):
        link = ch347.open("fake:0")
        link.close()
        link.close()
        self.assertEqual(len(self.fake.closed), 1)

    def test_configure_forwards_framing_to_backend(self):
        link = ch347.open("fake:0")
        settings = link.uart.configure(baud=921_600, bits=7, parity="even", stop=2,
                                       byte_timeout=10)
        self.assertEqual(settings["baud"], 921_600)
        self.assertEqual(
            self.fake.uart_settings,
            {
                "baud_rate": 921_600,
                "data_bits": 7,
                "parity_code": 2,
                "stop_code": 2,
                "byte_timeout": 10,
            },
        )
        self.assertEqual(self.fake.timeouts[-1], (link.handle, 2000, 2000))
        link.close()

    def test_configure_rejects_out_of_range_values(self):
        link = ch347.open("fake:0")
        with self.assertRaises(InvalidArgument):
            link.uart.configure(baud=100)
        with self.assertRaises(InvalidArgument):
            link.uart.configure(bits=9)
        with self.assertRaises(InvalidArgument):
            link.uart.configure(parity="evenn")
        with self.assertRaises(InvalidArgument):
            link.uart.configure(stop=1.25)
        with self.assertRaises(InvalidArgument):
            link.uart.configure(byte_timeout=256)
        link.close()

    def test_write_before_configure_is_rejected(self):
        link = ch347.open("fake:0")
        with self.assertRaises(NotConfigured):
            link.uart.write(b"\x01")
        with self.assertRaises(NotConfigured):
            link.uart.read()
        link.close()

    def test_write_and_read_round_trip(self):
        link = ch347.open("fake:0")
        link.uart.configure()
        self.fake.uart_bytes = [bytes.fromhex("EF01FFFFFFFF07000300000A")]
        self.assertEqual(link.uart.write(b"\xEF\x01"), 2)
        self.assertEqual(self.fake.uart_writes, [b"\xEF\x01"])
        data = link.uart.read(timeout=500)
        self.assertEqual(data, bytes.fromhex("EF01FFFFFFFF07000300000A"))
        self.assertEqual(self.fake.timeouts[-1], (link.handle, 500, 500))
        link.close()

    def test_idle_read_returns_empty_bytes(self):
        link = ch347.open("fake:0")
        link.uart.configure()
        self.assertEqual(link.uart.read(timeout=100), b"")
        link.close()

    def test_read_rejects_zero_max_bytes(self):
        link = ch347.open("fake:0")
        link.uart.configure()
        with self.assertRaises(InvalidArgument):
            link.uart.read(max_bytes=0)
        link.close()

    def test_context_manager_closes_device(self):
        with ch347.open("fake:0") as link:
            link.uart.configure()
        self.assertEqual(len(self.fake.closed), 1)


class DeviceLifecycleTest(FakeBackendTestCase):
    def test_open_unknown_path_reports_device_not_found(self):
        with self.assertRaises(ch347.DeviceNotFound):
            ch347.open("fake:9")

    def test_opening_same_interface_twice_reports_busy(self):
        first = ch347.open("fake:0")
        with self.assertRaises(ch347.DeviceBusy):
            ch347.open("fake:0")
        first.close()

    def test_open_all_opens_every_interface(self):
        links = ch347.open_all()
        self.assertEqual(sorted(link.role for link in links), ["i2c", "uart"])
        for link in links:
            link.close()

    def test_list_devices_reflects_backend(self):
        devices = ch347.list_devices()
        self.assertEqual([d.path for d in devices], ["fake:0", "fake:1"])
        self.assertTrue(all(d.backend == "fake" for d in devices))


if __name__ == "__main__":
    unittest.main()