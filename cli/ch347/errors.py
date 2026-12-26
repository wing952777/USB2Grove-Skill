"""Error hierarchy for :mod:`ch347`.

Every backend (macOS vendor library, Linux ``/dev/hidraw`` character device,
Windows ``CH347DLL``) raises the same exceptions so callers can stay
platform-neutral.
"""
from __future__ import annotations


class CH347Error(Exception):
    """Base class for every failure reported by this package."""

    def __init__(self, message: str, code: str = "CH347_ERROR") -> None:
        super().__init__(message)
        self.code = code


class LibraryNotFound(CH347Error):
    """The vendor shared library could not be located or loaded."""

    def __init__(self, message: str) -> None:
        super().__init__(message, "LIBRARY_NOT_FOUND")


class DeviceNotFound(CH347Error):
    """The requested interface is not currently enumerated."""

    def __init__(self, message: str) -> None:
        super().__init__(message, "DEVICE_NOT_FOUND")


class DeviceBusy(CH347Error):
    """The interface is already held by another process or session."""

    def __init__(self, message: str) -> None:
        super().__init__(message, "DEVICE_BUSY")


class NotConfigured(CH347Error):
    """A UART/I2C operation was attempted before ``configure()``."""

    def __init__(self, message: str = "请先调用 configure()") -> None:
        super().__init__(message, "NOT_CONFIGURED")


class WrongInterface(CH347Error):
    """An operation was requested on the wrong CH347 function."""

    def __init__(self, message: str) -> None:
        super().__init__(message, "WRONG_INTERFACE")


class InvalidArgument(CH347Error, ValueError):
    """An argument is outside the range the hardware or library accepts."""

    def __init__(self, message: str) -> None:
        CH347Error.__init__(self, message, "INVALID_ARGUMENT")


class TransferFailed(CH347Error):
    """The transfer was partially ACKed, or the library reported failure."""

    def __init__(self, message: str) -> None:
        super().__init__(message, "TRANSFER_FAILED")


class NotSupported(CH347Error):
    """The requested feature does not exist in this platform's vendor library."""

    def __init__(self, message: str) -> None:
        super().__init__(message, "NOT_SUPPORTED")