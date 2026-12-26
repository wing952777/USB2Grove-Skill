"""Struct-layout and identifier-parsing assertions.

The macOS and Windows backends pass packed C structures straight to the vendor
libraries, so a wrong size or field offset silently corrupts device discovery.
These tests pin the layout to the arithmetic in WCH's headers; they run on any
platform because they only use ``ctypes``.
"""
import ctypes
import unittest

from ch347._darwin import DEV_LIST_SIZE, DEV_OBJ_SIZE, _DeviceObject
try:
    from ch347._linux import _INTERFACE_RE, _role_from_phys
except ImportError:  # Windows does not provide fcntl.
    _INTERFACE_RE = _role_from_phys = None
from ch347._windows import DeviceInfo, _ids_from_device_id, _parse_path
from ch347.device import Device


class DarwinStructTest(unittest.TestCase):
    def test_dev_obj_is_232_bytes(self):
        self.assertEqual(ctypes.sizeof(_DeviceObject), DEV_OBJ_SIZE)
        self.assertEqual(DEV_OBJ_SIZE, 232)

    def test_dev_obj_field_offsets_match_header(self):
        expected = {
            "dev_handle": 0,
            "location_id": 4,
            "dev_name": 8,
            "dev_func": 208,
            "interface_num": 212,
            "chip_type": 216,
            "ch347t_mode": 220,
            "vendor_id": 224,
            "product_id": 228,
        }
        for name, offset in expected.items():
            self.assertEqual(getattr(_DeviceObject, name).offset, offset, name)

    def test_dev_list_holds_32_records_plus_count(self):
        # 32 packed records + uint8 count + 7 bytes tail padding = 7432.
        self.assertEqual(DEV_LIST_SIZE, 232 * 32 + 8)


class WindowsStructTest(unittest.TestCase):
    def test_device_info_is_packed(self):
        # MAX_PATH=260 and every field packed: 1+260+1+1+64+1+8+2+2+1+1+1+1
        # +64+64+4+4+64+1
        self.assertEqual(ctypes.sizeof(DeviceInfo), 537 + ctypes.sizeof(ctypes.c_void_p))

    def test_device_info_offsets(self):
        expected = {
            "index": 0,
            "device_path": 1,
            "usb_class": 261,
            "func_type": 262,
            "device_id": 263,
            "chip_mode": 327,
            "dev_handle": 328,
            "ch347_if_num": 341,
            "product_string": 344,
            "manufacturer_string": 408,
            "write_timeout": 472,
            "read_timeout": 476,
            "func_desc": 480,
            "firmware_version": 544,
        }
        for name, offset in expected.items():
            if offset > 328:
                offset += ctypes.sizeof(ctypes.c_void_p) - 8
            self.assertEqual(getattr(DeviceInfo, name).offset, offset, name)

    def test_device_id_parsing(self):
        self.assertEqual(
            _ids_from_device_id(r"USB\VID_1A86&PID_55DC&MI_01"), (0x1A86, 0x55DC)
        )
        self.assertEqual(_ids_from_device_id(""), (0, 0))
        self.assertEqual(_ids_from_device_id(r"USB\VID_1a86&PID_55dc"), (0x1A86, 0x55DC))

    def test_windows_path_parsing(self):
        self.assertEqual(_parse_path("win:i2c:3"), 3)
        self.assertEqual(_parse_path("win:uart:3"), 3)
        with self.assertRaises(Exception):
            _parse_path("mac:1")
        with self.assertRaises(Exception):
            _parse_path("win:notanumber")
        with self.assertRaises(Exception):
            _parse_path("win:3")


@unittest.skipIf(_role_from_phys is None, "Linux backend requires fcntl")
class LinuxPhysTest(unittest.TestCase):
    def test_interface_suffix_decides_role(self):
        self.assertEqual(_role_from_phys("1-1.2:1.0/0003:1A86:55DC"), "uart")
        self.assertEqual(_role_from_phys("1-1.2:1.1/0003:1A86:55DC"), "i2c")

    def test_input_node_fallback(self):
        self.assertEqual(_role_from_phys("/devices/.../input0"), "uart")
        self.assertEqual(_role_from_phys("/devices/.../input2"), None)

    def test_interface_regex(self):
        match = _INTERFACE_RE.search("0003:1A86:55DC.0007")
        self.assertIsNone(match)
        self.assertEqual(_INTERFACE_RE.search(":1.1").group(1), "1")


class DeviceTest(unittest.TestCase):
    def test_mode2_detection(self):
        device = Device(path="x", role="i2c", chip_mode=2, product_id=0x55DC)
        self.assertTrue(device.is_mode2)
        self.assertEqual(device.chip_name, "unknown(None)")

        chip = Device(path="x", role="i2c", chip_type=1)
        self.assertEqual(chip.chip_name, "CH347T")

    def test_as_dict_is_json_ready(self):
        device = Device(path="mac:20000000", role="uart", interface_number=0,
                        chip_mode=2, chip_type=1, function=0, name="CH347T")
        payload = device.as_dict()
        self.assertEqual(payload["path"], "mac:20000000")
        self.assertEqual(payload["role"], "uart")
        self.assertEqual(payload["chip_name"], "CH347T")


if __name__ == "__main__":
    unittest.main()
