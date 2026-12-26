"""Environment diagnostics. Never scan I2C or send UART data."""
from __future__ import annotations

import os
import platform
import struct
import sys
from pathlib import Path

import ch347
from ch347 import _library
from ch347._symbols import declare


def linux_permission_issues(sysfs: Path = Path("/sys/class/hidraw")) -> list[str]:
    """Identify inaccessible CH347 nodes using readable sysfs metadata."""
    denied = []
    for entry in sorted(sysfs.glob("hidraw*")):
        try:
            fields = dict(line.split("=", 1) for line in
                          (entry / "device/uevent").read_text().splitlines() if "=" in line)
            _, vendor, product = fields.get("HID_ID", "::").split(":")
            is_ch347 = (int(vendor, 16) == ch347.WCH_VENDOR_ID and
                        int(product, 16) in ch347.ALL_PRODUCT_IDS)
        except (OSError, ValueError):
            continue
        node = Path("/dev") / entry.name
        if is_ch347 and not os.access(node, os.R_OK | os.W_OK):
            denied.append(str(node))
    return denied


def run(args) -> tuple[dict, str]:
    checks = []
    next_steps = []
    devices = []
    environment_ready = False
    hardware_ready = False

    def check(name, status, message):
        checks.append({"name": name, "status": status, "message": message})

    check("python", "pass", f"Python {platform.python_version()} · {sys.executable}")
    try:
        key = _library.platform_key()
        check("platform", "pass", f"{key} {platform.machine()} ({8 * struct.calcsize('P')}-bit Python)")
        if key in ("linux", "windows"):
            check("hardware_validation", "warning", "此平台尚待 USB2Grove 实机验收；软件测试不能替代硬件验证。")
        lib = _library.load_library()
        declare(lib, key)  # Check ABI entry points without configuring interfaces.
        check("native_library", "pass", str(_library.library_path()))
        environment_ready = True
        if args.no_device:
            check("devices", "skipped", "已跳过硬件枚举。")
        else:
            denied = linux_permission_issues() if key == "linux" else []
            if denied:
                check("usb_permissions", "error", "没有读写权限：" + ", ".join(denied))
                next_steps.append("按安装指南配置仅限 USB2Grove (1a86:55dc) 的 udev 规则，然后拔插设备。")
            devices = [d.as_dict() for d in ch347.list_devices()]
            mode2 = [d for d in devices if d.get("chip_mode") == 2 or
                     d.get("product_id") == ch347.PRODUCT_CH347T_MODE2]
            roles = {d["role"] for d in mode2}
            hardware_ready = {"i2c", "uart"}.issubset(roles) and not denied
            if hardware_ready:
                check("devices", "pass", "已发现模式 2 的 I²C、UART 接口；尚未验证外接模块或多板接口配对。")
            elif devices:
                check("devices", "error" if args.require_device else "warning",
                      "未同时发现模式 2 的 I²C、UART 接口。")
                next_steps.append("确认 USB2Grove 处于模式 2，释放其他程序占用，重新插拔后执行 list。")
            else:
                check("devices", "error" if args.require_device else "warning", "尚未检测到 CH347 接口。")
                next_steps.append("连接 USB2Grove，检查 USB 数据线、模式 2 和系统 USB 权限后重跑 doctor --require-device。")
    except (ch347.CH347Error, OSError, AttributeError) as exc:
        check("native_library" if not environment_ready else "devices", "error", str(exc))
        if not environment_ready:
            next_steps.append("使用 skill 的 scripts/setup_env.py --sdk 官方SDK路径，或 --library 匹配当前系统和 Python 架构的动态库路径。")
            if os.environ.get("CH347_LIB"):
                next_steps.append("已设置 CH347_LIB；核对该路径，或清除此变量后重试使用已导入的库。")
        else:
            next_steps.append("检查 USB 权限、设备连接及其他程序占用；参阅 references/setup.md。")

    ok = not any(item["status"] == "error" for item in checks)
    result = {"ok": ok, "environment_ready": environment_ready,
              "hardware_ready": hardware_ready, "checks": checks,
              "devices": devices, "count": len(devices), "next_steps": next_steps}
    lines = [f"[{item['status'].upper()}] {item['name']}: {item['message']}" for item in checks]
    lines += [f"下一步：{step}" for step in next_steps]
    return result, "\n".join(lines)
