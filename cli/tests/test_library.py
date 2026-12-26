"""Check DLL compatibility without loading native code or touching USB."""
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ch347 import _library
from ch347.errors import LibraryNotFound


class WindowsLibraryTest(unittest.TestCase):
    def test_pe_architecture_must_match_python(self):
        with tempfile.TemporaryDirectory() as folder:
            library = Path(folder) / "vendor.dll"
            header = bytearray(64)
            header[:2] = b"MZ"
            struct.pack_into("<I", header, 60, 64)
            for arch, machine in (("x86", 0x014C), ("amd64", 0x8664), ("arm64", 0xAA64)):
                library.write_bytes(header + b"PE\0\0" + struct.pack("<H", machine))
                with self.subTest(arch=arch), patch.object(_library, "windows_arch_dir", return_value=arch):
                    _library._validate_windows_library(library)
                wrong_arch = "arm64" if arch != "arm64" else "amd64"
                with patch.object(_library, "windows_arch_dir", return_value=wrong_arch):
                    with self.assertRaisesRegex(LibraryNotFound, "架构不匹配"):
                        _library._validate_windows_library(library)

    def test_x64_dll_is_rejected_on_arm64_before_loading_or_redirecting_stdout(self):
        with tempfile.TemporaryDirectory() as folder:
            library = Path(folder) / "CH347DLLA64.DLL"
            header = bytearray(64)
            header[:2] = b"MZ"
            struct.pack_into("<I", header, 60, 64)
            library.write_bytes(header + b"PE\0\0" + struct.pack("<H", 0x8664))
            with patch.object(_library, "_lib", None), \
                    patch.object(_library, "platform_key", return_value="windows"), \
                    patch.object(_library, "windows_arch_dir", return_value="arm64"), \
                    patch.object(_library, "silence_vendor_output") as silence:
                with self.assertRaisesRegex(LibraryNotFound, "x86-64"):
                    _library.load_library(library)
                silence.assert_not_called()

    def test_malformed_dll_is_reported(self):
        with tempfile.TemporaryDirectory() as folder:
            library = Path(folder) / "vendor.dll"
            library.write_bytes(b"not a dll")
            with patch.object(_library, "windows_arch_dir", return_value="amd64"):
                with self.assertRaisesRegex(LibraryNotFound, "无法读取 Windows DLL 架构"):
                    _library._validate_windows_library(library)


class LibraryOverrideTest(unittest.TestCase):
    def test_missing_explicit_override_does_not_fall_back_to_bundled_library(self):
        with tempfile.TemporaryDirectory() as folder:
            missing = str(Path(folder) / "missing-library")
            with patch.dict("os.environ", {"CH347_LIB": missing}), \
                    patch.object(_library, "candidate_paths") as candidates:
                with self.assertRaisesRegex(LibraryNotFound, "CH347_LIB"):
                    _library.find_library()
                candidates.assert_not_called()


if __name__ == "__main__":
    unittest.main()
