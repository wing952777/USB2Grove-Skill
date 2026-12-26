"""Exercise the actual committed wheel without a vendor SDK or hardware access."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


class PublishedSkillTests(unittest.TestCase):
    def test_actual_skill_installs_from_outside_repository_and_reports_missing_sdk(self):
        source = Path(__file__).resolve().parents[1] / "usb2grove"
        with tempfile.TemporaryDirectory(prefix="usb2grove published test ") as folder:
            root = Path(folder)
            skill = root / "installed skill"
            shutil.copytree(source, skill, ignore=shutil.ignore_patterns(".venv", "__pycache__"))
            work = root / "unrelated directory"
            work.mkdir()
            env = os.environ.copy()
            for key in ("USB2GROVE_VENV", "PYTHONPATH", "PYTHONHOME", "CH347_LIB"):
                env.pop(key, None)
            # A nonexistent explicit library stops before setup's doctor so this
            # test never loads a possibly installed system-wide WCH library.
            result = subprocess.run([sys.executable, str(skill / "scripts/setup_env.py"),
                                     "--library", str(root / "missing-library")],
                                    cwd=work, env=env, capture_output=True, encoding="utf-8", errors="replace")
            self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
            python = skill / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
            self.assertTrue(python.is_file())
            command = [sys.executable, str(skill / "scripts/usb2grove.py")]
            help_result = subprocess.run([*command, "--help"], cwd=work, env=env,
                                         capture_output=True, encoding="utf-8", errors="replace")
            self.assertEqual(help_result.returncode, 0, help_result.stderr)
            self.assertIn("doctor", help_result.stdout)
            env["CH347_LIB"] = str(root / "intentionally-absent-sdk")
            doctor = subprocess.run([*command, "doctor", "--no-device", "--json"],
                                    cwd=work, env=env, capture_output=True, encoding="utf-8", errors="replace")
            self.assertEqual(doctor.returncode, 2, doctor.stdout + doctor.stderr)
            report = json.loads(doctor.stdout)
            self.assertFalse(report["environment_ready"])
            self.assertFalse(report["hardware_ready"])
            self.assertTrue(report["next_steps"])
            imported = subprocess.run([str(python), "-I", "-X", "utf8", "-c",
                                      "import ch347; print(ch347.__file__)"],
                                     cwd=work, env=env, capture_output=True, encoding="utf-8", errors="replace")
            self.assertEqual(imported.returncode, 0, imported.stderr)
            self.assertTrue(Path(imported.stdout.strip()).resolve().is_relative_to((skill / ".venv").resolve()))


if __name__ == "__main__":
    unittest.main()
