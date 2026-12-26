# USB2Grove Skill

让能执行本机命令的 AI Agent 通过 USB2Grove 硬件调试 I²C 和 UART 设备。支持扫描 I²C 地址、按模块协议读写寄存器、监听串口、发送文本或 HEX 字节，以及单次请求响应。

本仓库可独立发布。`usb2grove/` 是完整 skill，包含操作指南、安装器、环境检查和离线 CLI wheel；安装时不需要仓库之外的硬件工程。版本 **0.1.0，预览版**。

## 安装 skill

需要 Python 3.9+（包含 `venv` 和 `ensurepip`）、USB 数据线、USB2Grove V1.0（CH347T 模式 2），以及能访问这台电脑 USB 的 Agent。普通网页聊天或未转发 USB 的云端沙盒不具备这个能力。

从 [GitHub 仓库](https://github.com/wing952777/USB2Grove-Skill) 下载，或使用 HTTPS 克隆：

```sh
git clone https://github.com/wing952777/USB2Grove-Skill.git
cd USB2Grove-Skill
```

把 **`usb2grove/` 整个文件夹**安装到客户端的 skill 目录。不要只复制 `SKILL.md`，也不要复制开发用的 `cli/`。对于使用 `~/.codex/skills` 的 Codex 环境，可在仓库根目录执行：

```sh
mkdir -p ~/.codex/skills
cp -R usb2grove ~/.codex/skills/
```

如果已经安装过，先查看并保留旧目录中的运行环境和自定义配置，再用新版文件更新；不要把不同版本的安装包混在一起。其他 Agent 使用其自身文档规定的 skill 目录。重载客户端的 skills 后，可以直接说：

> 用 $usb2grove 检查调试环境，并引导我完成第一次连接。

## 第一次运行

以下命令从已安装的 `usb2grove/` 目录执行；也可以将脚本路径换成绝对路径。Windows 将 `python3` 换为 `py -3`。

```sh
python3 scripts/setup_env.py
```

安装器校验随包 wheel，并离线创建 `.venv`。首次没有 WCH 原生库时，会保留已装好的 CLI，返回诊断与导入指引。按 [安装指南](usb2grove/references/setup.md) 从 WCH 官网取得对应 SDK，再运行：

```sh
python3 scripts/setup_env.py --sdk "/本机路径/官方SDK.zip"
```

也可用 `--library` 导入已有的匹配动态库。macOS 官方 SDK 提供静态库，安装器会使用本机 Apple Command Line Tools 链接，无需完整 Xcode。CLI wheel 不包含 WCH 原生库；相关来源与许可边界见 [第三方说明](usb2grove/THIRD_PARTY_NOTICES.md)。

连接硬件、确认接线和电平后：

```sh
python3 scripts/usb2grove.py doctor --require-device --json
python3 scripts/usb2grove.py list --json
python3 scripts/usb2grove.py i2c scan --json
python3 scripts/usb2grove.py uart monitor --baud 115200 --duration-ms 3000 --json
```

`doctor` 检查环境并枚举接口，不扫描总线或发送模块数据。默认允许未连接设备，须查看 `hardware_ready`；`--require-device` 才会在缺少模式 2 双接口时失败。`--no-device` 完全跳过枚举。接口存在不代表外接模块已经验证。

I²C 的 ACK 不代表已识别模块型号；寄存器含义和 UART 数据帧需要模块协议。电源与信号电平必须按模块规格独立设置，UART TX/RX 交叉连接并共地。详细操作见 [Skill](usb2grove/SKILL.md) 和 [CLI 说明](cli/README.md)。

## 平台状态

| 平台 | 当前状态 | 首次使用要求 |
| --- | --- | --- |
| macOS arm64 / x86-64 | 项目已有 macOS + USB2Grove V1.0 实测记录；不表示两个架构都逐项验收 | 官方 macOS SDK；从静态库链接时需 Apple Command Line Tools |
| Windows x86 / x86-64 | 已实现并修复后端，待实机验收 | 匹配 Python 架构的官方 DLL；模式 2 使用 HID |
| Linux | 已实现并修复后端，待实机验收 | 匹配架构的官方 `.so`；`hidraw` 读写权限 |
| Windows 原生 ARM64 Python | 当前常见官方 ZIP 缺少已核实的 ARM64 DLL，不列为可用平台 | 不可把文件名中的 `A64` 当成 ARM64；安装器拒绝不兼容库 |

CLI 不实现 SPI、GPIO、JTAG；UART 不保证硬实时或一次读取恰好是一帧。多轮协议交互使用 Python SDK。

## 维护与发布

```text
usb2grove/             用户安装的完整 skill
  scripts/             离线安装、SDK 导入、CLI launcher
  assets/              纯 Python wheel 与 SHA-256 清单
  references/setup.md  平台安装、接线、诊断
cli/                   CLI / SDK 源码与无硬件测试
tests/                 独立 skill 安装回归测试
tools/                 构建与产物一致性检查
```

`cli/` 是此独立仓库的源码；维护时不要依赖父目录的 `python/`。更新 CLI 后，安装好构建依赖 `setuptools>=58`、`wheel`，从仓库根目录执行：

```sh
python3 tools/build_release.py
python3 tools/build_release.py --check
python3 -m unittest discover -s tests
```

CLI 测试从 `cli/` 运行 `python3 -m unittest discover -s tests`。GitHub Actions 会在 macOS、Windows、Linux 的隔离环境中运行无硬件测试；CI 成功不等同于硬件验收。实际发布前的验证方式见 [发布说明](RELEASE.md)。

项目代码采用 [MIT](LICENSE) 许可。SDK 归档、用户导入的库、虚拟环境和运行日志不进入公开仓库。
