"""I2C channel behaviour against the fake backend."""
import unittest

import ch347
from ch347.errors import InvalidArgument, NotConfigured, WrongInterface

from _support import FakeBackendTestCase


class I2CSessionTest(FakeBackendTestCase):
    def test_uart_device_has_no_i2c_channel(self):
        link = ch347.open("fake:0")
        with self.assertRaises(WrongInterface):
            _ = link.i2c
        link.close()

    def test_configure_maps_speed_to_mode_bits(self):
        link = ch347.open("fake:1")
        settings = link.i2c.configure(speed=400_000)
        self.assertEqual(self.fake.i2c_mode, ch347.I2C_CLOCK_MODES[400_000])
        self.assertEqual(settings["speed"], 400_000)
        self.assertFalse(settings["clock_stretch"])
        self.assertIsNone(self.fake.i2c_stretch)  # untouched when not requested
        link.close()

    def test_configure_enables_clock_stretch_on_request(self):
        link = ch347.open("fake:1")
        link.i2c.configure(speed=100_000, clock_stretch=True)
        self.assertTrue(self.fake.i2c_stretch)
        link.close()

    def test_configure_rejects_unknown_speed(self):
        link = ch347.open("fake:1")
        with self.assertRaises(InvalidArgument):
            link.i2c.configure(speed=123_456)
        link.close()

    def test_transfer_requires_configuration(self):
        link = ch347.open("fake:1")
        with self.assertRaises(NotConfigured):
            link.i2c.transfer(0x29)
        with self.assertRaises(NotConfigured):
            link.i2c.scan()
        link.close()

    def test_register_read_builds_write_then_read_stream(self):
        link = ch347.open("fake:1")
        link.i2c.configure()
        acks, data = link.i2c.transfer(0x29, write=b"\x00", read=2)
        handle, stream, read_length = self.fake.i2c_log[-1]
        self.assertEqual(handle, link.handle)
        self.assertEqual(stream, bytes([0x29 << 1, 0x00]))
        self.assertEqual(read_length, 2)
        self.assertEqual(acks, 3)
        self.assertEqual(data, b"\x29\x2a")
        link.close()

    def test_pure_read_uses_address_with_read_bit(self):
        link = ch347.open("fake:1")
        link.i2c.configure()
        link.i2c.transfer(0x29, read=1)
        _, stream, _ = self.fake.i2c_log[-1]
        self.assertEqual(stream, bytes([(0x29 << 1) | 1]))
        link.close()

    def test_address_only_write_probe(self):
        link = ch347.open("fake:1")
        link.i2c.configure()
        acks, data = link.i2c.probe(0x29), None
        _, stream, read_length = self.fake.i2c_log[-1]
        self.assertEqual(stream, bytes([0x29 << 1]))
        self.assertEqual(read_length, 0)
        self.assertTrue(acks)
        link.close()

    def test_absent_address_returns_zero_acks_and_no_data(self):
        link = ch347.open("fake:1")
        link.i2c.configure()
        acks, data = link.i2c.transfer(0x40, write=b"\x00", read=2)
        self.assertEqual(acks, 0)
        self.assertEqual(data, b"")
        self.assertFalse(link.i2c.probe(0x40))
        link.close()

    def test_scan_reports_only_acked_addresses(self):
        link = ch347.open("fake:1")
        link.i2c.configure()
        self.assertEqual(link.i2c.scan(), [0x29])
        link.close()

    def test_scan_rejects_inverted_range(self):
        link = ch347.open("fake:1")
        link.i2c.configure()
        with self.assertRaises(InvalidArgument):
            link.i2c.scan(first=0x50, last=0x10)
        link.close()

    def test_short_ack_discards_partial_data(self):
        """A device that NACKs mid-transfer must not yield stale buffer data."""
        link = ch347.open("fake:1")
        link.i2c.configure()
        # The fake ACKs the address byte but not the register byte, while the
        # device table claims a full transfer is possible.
        self.fake.i2c_devices[0x29] = 1
        acks, data = link.i2c.transfer(0x29, write=b"\x00", read=2)
        self.assertEqual(acks, 1)
        self.assertEqual(data, b"")
        link.close()

    def test_register_helpers(self):
        link = ch347.open("fake:1")
        link.i2c.configure()
        self.assertEqual(link.i2c.read_register(0x29, 0x00, 1), b"\x29")
        self.assertEqual(link.i2c.write_register(0x29, 0x10), 3)
        _, stream, _ = self.fake.i2c_log[-1]
        self.assertEqual(stream, bytes([0x29 << 1, 0x10]))
        link.close()

    def test_register_helpers_reject_bad_input(self):
        link = ch347.open("fake:1")
        link.i2c.configure()
        with self.assertRaises(InvalidArgument):
            link.i2c.read_register(0x29, 0x100)
        with self.assertRaises(InvalidArgument):
            link.i2c.transfer(0x80)
        with self.assertRaises(InvalidArgument):
            link.i2c.transfer(0x29, read=5000)
        link.close()

    def test_empty_read_is_an_error(self):
        link = ch347.open("fake:1")
        link.i2c.configure()
        self.fake.i2c_devices[0x50] = 0
        with self.assertRaises(InvalidArgument):
            link.i2c.read_register(0x50, 0x00, 2)
        link.close()


if __name__ == "__main__":
    unittest.main()