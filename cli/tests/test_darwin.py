"""Enumeration behaviour for the macOS backend without hardware.

``CH34xInit`` is called once per process and ``CH34xGetDeviceList`` returns -1
when nothing is plugged in.  That case must look like an empty list rather than
an error, otherwise every caller has to special-case an unplugged cable.
"""
import ctypes
import unittest

from ch347._darwin import DEV_LIST_SIZE, DarwinBackend
from ch347._symbols import Symbols
from ch347.device import Device
from ch347.errors import CH347Error


class StubDarwinLib:
    """Minimal stand-in exposing the two enumeration entry points."""

    def __init__(self, get_list_result=0, devices=()):
        self.get_list_result = get_list_result
        self.devices = list(devices)
        self.init_calls = 0

    def CH34xInit(self, plug_in, plug_out):
        self.init_calls += 1
        return 0

    def CH34xGetDeviceList(self, buffer_ref):
        if self.get_list_result != 0:
            return self.get_list_result
        raw = ctypes.string_at(buffer_ref).ljust(DEV_LIST_SIZE, b"\x00")
        data = bytearray(raw)
        for index, device in enumerate(self.devices):
            offset = index * 232
            data[offset:offset + 4] = device["handle"].to_bytes(4, "little")
            data[offset + 4:offset + 8] = (0x01120000).to_bytes(4, "little")
            name = device.get("name", "CH347T.HID").encode()
            data[offset + 8:offset + 8 + len(name)] = name
            data[offset + 208:offset + 212] = device["func"].to_bytes(4, "little")
            data[offset + 212:offset + 216] = device["interface"].to_bytes(4, "little")
            data[offset + 216:offset + 220] = (1).to_bytes(4, "little")
            data[offset + 220:offset + 224] = (2).to_bytes(4, "little")
            data[offset + 224:offset + 228] = (0x1A86).to_bytes(4, "little")
            data[offset + 228:offset + 232] = (0x55DC).to_bytes(4, "little")
        ctypes.memmove(buffer_ref, bytes(data), DEV_LIST_SIZE)
        return 0


def _symbols(lib) -> Symbols:
    def unused(*args, **kwargs):  # pragma: no cover - never called here
        raise AssertionError("unexpected call")

    return Symbols(
        lib=lib,
        platform="darwin",
        open_device=unused,
        close_device=unused,
        set_timeout=unused,
        uart_open=unused,
        uart_close=unused,
        uart_init=unused,
        uart_write=unused,
        uart_read=unused,
        i2c_set=unused,
        i2c_set_stretch=unused,
        i2c_transfer_retack=unused,
        library_info=unused,
        enumerator="CH34xGetDeviceList",
    )


class DarwinEnumerationTest(unittest.TestCase):
    def test_no_devices_is_an_empty_list(self):
        lib = StubDarwinLib(get_list_result=-1)
        backend = DarwinBackend(_symbols(lib))
        backend.init_library()
        self.assertEqual(backend.enumerate_devices(), [])
        self.assertEqual(lib.init_calls, 1)

    def test_both_interfaces_are_decoded(self):
        lib = StubDarwinLib(
            devices=[
                {"handle": 0x20000000, "func": 0, "interface": 0, "name": "CH347T.HID.UART"},
                {"handle": 0x20000001, "func": 1, "interface": 1, "name": "CH347T.HID.SPII2C"},
            ]
        )
        backend = DarwinBackend(_symbols(lib))
        devices = backend.enumerate_devices()
        self.assertEqual([device.path for device in devices],
                         ["mac:20000000", "mac:20000001"])
        self.assertEqual([device.role for device in devices], ["uart", "i2c"])
        self.assertEqual([device.name for device in devices],
                         ["CH347T.HID.UART", "CH347T.HID.SPII2C"])
        self.assertTrue(all(device.chip_mode == 2 for device in devices))
        self.assertTrue(all(device.backend == "darwin" for device in devices))

    def test_unexpected_return_code_raises(self):
        lib = StubDarwinLib(get_list_result=-7)
        backend = DarwinBackend(_symbols(lib))
        with self.assertRaises(CH347Error):
            backend.enumerate_devices()


class DarwinPathTest(unittest.TestCase):
    def test_path_round_trip(self):
        from ch347._darwin import _parse_path

        self.assertEqual(_parse_path("mac:20000000"), 0x20000000)
        with self.assertRaises(Exception):
            _parse_path("win:0")
        with self.assertRaises(Exception):
            _parse_path("mac:zzz")


class DeviceRoleTest(unittest.TestCase):
    def test_unknown_function_has_no_role(self):
        device = Device(path="mac:20000002", role=None, function=7)
        self.assertIsNone(device.role)


if __name__ == "__main__":
    unittest.main()