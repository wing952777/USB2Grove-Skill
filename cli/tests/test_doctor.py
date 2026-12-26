"""Doctor separates installation readiness from attached hardware, without bus I/O."""
import argparse
from dataclasses import replace
from pathlib import Path
import tempfile
from unittest.mock import patch

import ch347
from usb2grove import doctor
from _support import FakeBackendTestCase


class DoctorTests(FakeBackendTestCase):
    def run_doctor(self, **kwargs):
        args = argparse.Namespace(no_device=False, require_device=False)
        vars(args).update(kwargs)
        with patch.object(doctor._library, "platform_key", return_value="darwin"), \
             patch.object(doctor._library, "load_library", return_value=object()), \
             patch.object(doctor._library, "library_path", return_value=Path("/test/library")), \
             patch.object(doctor, "declare"):
            return doctor.run(args)[0]

    def test_ready_checks_never_open_or_use_bus(self):
        result = self.run_doctor(require_device=True)
        self.assertTrue(result["environment_ready"])
        self.assertTrue(result["hardware_ready"])
        self.assertTrue(result["ok"])
        self.assertEqual(self.fake.opened, [])
        self.assertEqual(self.fake.uart_writes, [])
        self.assertEqual(self.fake.i2c_log, [])

    def test_no_device_does_not_fail_installation_but_strict_check_fails(self):
        self.fake.devices.clear()
        self.assertTrue(self.run_doctor()["ok"])
        result = self.run_doctor(require_device=True)
        self.assertTrue(result["environment_ready"])
        self.assertFalse(result["hardware_ready"])
        self.assertFalse(result["ok"])

    def test_no_device_flag_does_not_enumerate(self):
        with patch.object(ch347, "list_devices") as enumerate_devices:
            result = self.run_doctor(no_device=True)
        enumerate_devices.assert_not_called()
        self.assertTrue(result["ok"])
        self.assertFalse(result["hardware_ready"])

    def test_other_mode_is_not_reported_as_ready(self):
        self.fake.devices = [replace(d, product_id=0x55DB, chip_mode=1) for d in self.fake.devices]
        self.assertFalse(self.run_doctor(require_device=True)["ok"])

    def test_missing_library_provides_installation_step(self):
        args = argparse.Namespace(no_device=False, require_device=False)
        with patch.object(doctor._library, "load_library", side_effect=ch347.LibraryNotFound("missing")):
            result, _ = doctor.run(args)
        self.assertFalse(result["ok"])
        self.assertFalse(result["environment_ready"])
        self.assertIn("--sdk", result["next_steps"][0])
        self.assertEqual(self.fake.opened, [])

    def test_permission_check_filters_unrelated_usb_devices(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, identity in [("hidraw0", "0003:00001A86:000055DC"),
                                   ("hidraw1", "0003:0000046D:0000C077")]:
                entry = root / name / "device"
                entry.mkdir(parents=True)
                (entry / "uevent").write_text("HID_ID=" + identity)
            with patch.object(doctor.os, "access", return_value=False):
                self.assertEqual(doctor.linux_permission_issues(root), [str(Path("/dev") / "hidraw0")])
