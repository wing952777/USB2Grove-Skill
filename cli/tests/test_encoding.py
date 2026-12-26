"""Exercise real redirected output without loading a vendor library or USB."""
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest


class RedirectedOutputTest(unittest.TestCase):
    def child(self, arguments):
        environment = os.environ.copy()
        environment.update(PYTHONIOENCODING="cp1252", PYTHONUTF8="0",
                           PYTHONDONTWRITEBYTECODE="1")
        for name in ("PYTHONPATH", "PYTHONHOME"):
            environment.pop(name, None)
        return subprocess.run(
            [sys.executable, *arguments], cwd=Path(__file__).resolve().parents[1],
            env=environment, capture_output=True, encoding="utf-8", timeout=20,
        )

    def test_help_and_json_parameter_errors_are_utf8_on_ansi_pipes(self):
        help_result = self.child(["-m", "usb2grove", "--help"])
        self.assertEqual(help_result.returncode, 0, help_result.stderr)
        self.assertIn("调试", help_result.stdout)
        result = self.child(["-m", "usb2grove", "unknown-command", "--json"])
        self.assertEqual(result.returncode, 2, result.stderr)
        error = json.loads(result.stdout)
        self.assertEqual(error["error"]["code"], "INVALID_ARGUMENT")
        self.assertIn("查看用法", error["error"]["message"])
        self.assertEqual(result.stderr, "")

    def test_stderr_parameter_errors_are_utf8_on_ansi_pipes(self):
        result = self.child(["-m", "usb2grove", "unknown-command"])
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("查看用法", result.stderr)
        self.assertNotIn("UnicodeEncodeError", result.stderr)

    def test_vendor_stdout_redirection_preserves_cli_encoding(self):
        code = """
from usb2grove.cli import main
from ch347._library import silence_vendor_output, restore_vendor_output
status = main(['unknown-command', '--json'])
silence_vendor_output()
print('库输出重定向之后')
restore_vendor_output()
print('恢复标准输出之后')
raise SystemExit(status)
"""
        result = self.child(["-c", code])
        self.assertEqual(result.returncode, 2, result.stderr)
        lines = result.stdout.splitlines()
        self.assertEqual(json.loads(lines[0])["error"]["code"], "INVALID_ARGUMENT")
        self.assertEqual(lines[1:], ["库输出重定向之后", "恢复标准输出之后"])
        self.assertEqual(result.stderr, "")


if __name__ == "__main__":
    unittest.main()
