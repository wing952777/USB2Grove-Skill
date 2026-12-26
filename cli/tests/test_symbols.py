"""Required Windows exports are validated without calling native functions."""
import ctypes
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from ch347._symbols import declare


WINDOWS_EXPORTS = (
    "CH347GetDeviceInfor", "CH347Uart_GetDeviceInfor", "CH347Uart_SetTimeout",
    "CH347OpenDevice", "CH347CloseDevice", "CH347SetTimeout",
    "CH347Uart_Open", "CH347Uart_Close", "CH347Uart_Init", "CH347Uart_Write",
    "CH347Uart_Read", "CH347I2C_Set", "CH347I2C_SetStretch", "CH347StreamI2C_RetACK",
)


class WindowsSymbolTest(unittest.TestCase):
    def library(self):
        return SimpleNamespace(**{name: Mock(name=name) for name in WINDOWS_EXPORTS})

    def test_declares_discovery_and_uart_timeout_without_native_calls(self):
        library = self.library()
        declare(library, "windows")
        for name in ("CH347GetDeviceInfor", "CH347Uart_GetDeviceInfor"):
            function = getattr(library, name)
            self.assertEqual(function.argtypes, [ctypes.c_uint32, ctypes.c_void_p])
            self.assertIs(function.restype, ctypes.c_bool)
        self.assertEqual(library.CH347Uart_SetTimeout.argtypes, [ctypes.c_uint32] * 3)
        self.assertIs(library.CH347Uart_SetTimeout.restype, ctypes.c_bool)
        for name in WINDOWS_EXPORTS:
            getattr(library, name).assert_not_called()

    def test_missing_required_export_fails_environment_validation(self):
        for name in ("CH347GetDeviceInfor", "CH347Uart_GetDeviceInfor", "CH347Uart_SetTimeout"):
            with self.subTest(export=name):
                library = self.library()
                delattr(library, name)
                with self.assertRaisesRegex(AttributeError, name):
                    declare(library, "windows")


if __name__ == "__main__":
    unittest.main()
