"""Platform-neutral device description shared by all backends."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

#: Vendor and product IDs of the CH347 family.
WCH_VENDOR_ID = 0x1A86
PRODUCT_CH347T_MODE0 = 0x55DA
PRODUCT_CH347T_MODE1 = 0x55DB
PRODUCT_CH347T_MODE2 = 0x55DC
PRODUCT_CH347T_MODE3 = 0x55DD
PRODUCT_CH347F = 0x55DE
PRODUCT_CH339W = 0x55E7
PRODUCT_CH346D = 0x55EB

ALL_PRODUCT_IDS = (
    PRODUCT_CH347T_MODE0,
    PRODUCT_CH347T_MODE1,
    PRODUCT_CH347T_MODE2,
    PRODUCT_CH347T_MODE3,
    PRODUCT_CH347F,
    PRODUCT_CH339W,
    PRODUCT_CH346D,
)

#: Function identifiers. Linux/Windows label the SPI/I2C interface as "SPI_IIC".
FUNC_UART = 0
FUNC_SPI_I2C = 1

CHIP_CH341 = 0
CHIP_CH347T = 1
CHIP_CH347F = 2
CHIP_CH339W = 3
CHIP_CH346C = 4

CHIP_NAMES = {
    CHIP_CH341: "CH341",
    CHIP_CH347T: "CH347T",
    CHIP_CH347F: "CH347F",
    CHIP_CH339W: "CH339W",
    CHIP_CH346C: "CH346C",
}

#: USB class reported by the Windows DLL's ``UsbClass`` field.
USB_CLASS_VENDOR = 0
USB_CLASS_HID = 2
USB_CLASS_VCP = 3


@dataclass(frozen=True)
class Device:
    """One CH347 interface as reported by the platform backend.

    ``path`` is the stable identifier handed to :func:`ch347.open`.  Its format
    is backend-specific but always round-trips:

    ==========  ==========================================================
    macOS       ``mac:<dev_handle as 8 hex digits>``
    Linux       ``/dev/hidrawN`` (or ``/dev/ch34x_pisN`` in vendor mode)
    Windows     ``win:uart:<index>`` or ``win:i2c:<index>``
    ==========  ==========================================================
    """

    path: str
    role: Optional[str]
    vendor_id: int = WCH_VENDOR_ID
    product_id: int = PRODUCT_CH347T_MODE2
    interface_number: Optional[int] = None
    chip_mode: Optional[int] = None
    chip_type: Optional[int] = None
    function: Optional[int] = None
    name: str = ""
    serial_number: Optional[str] = None
    backend: str = ""

    @property
    def chip_name(self) -> str:
        return CHIP_NAMES.get(self.chip_type or -1, f"unknown({self.chip_type})")

    @property
    def is_mode2(self) -> bool:
        """True for the HID (driver-free) working mode used by USB2Grove."""
        return self.chip_mode == 2 or self.product_id == PRODUCT_CH347T_MODE2

    def as_dict(self) -> dict:
        return {
            "path": self.path,
            "role": self.role,
            "vendor_id": self.vendor_id,
            "product_id": self.product_id,
            "interface_number": self.interface_number,
            "chip_mode": self.chip_mode,
            "chip_type": self.chip_type,
            "chip_name": self.chip_name,
            "function": self.function,
            "name": self.name,
            "serial_number": self.serial_number,
            "backend": self.backend,
        }
