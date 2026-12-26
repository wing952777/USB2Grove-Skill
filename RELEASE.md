# 0.1.0 预览版

## 本版内容

- skill 独立包含离线 CLI wheel、校验清单、环境安装和官方 SDK 导入。
- 增加 `doctor`，分别报告环境、硬件枚举和权限状态；诊断不发送 I²C/UART 模块数据。
- 修复 Linux UART 重复打开及句柄丢失。
- Windows UART/I²C 按各自 SDK 枚举、打开、超时、关闭；修复无效句柄判断及同序号接口互相覆盖。
- Windows 路径改为 `win:uart:N` / `win:i2c:N`，调用方应重新枚举。
- 加载 DLL 前校验 PE 架构，拒绝 x86-64 DLL 被当成 ARM64；显式 `CH347_LIB` 无效时报告错误，不静默回退。
- 公开产物不附带 WCH 二进制，保留清晰的官方获取与本地导入流程。

## 验证记录与边界

仓库的单元测试和安装回归测试不需要实物，不会执行总线扫描或模块收发。它们验证参数处理、错误输出、平台调用边界、安装隔离和产物完整性。

本次本地验证：116 项 CLI 测试、15 项安装测试通过；skill 格式与发布包一致性检查通过。另以 CP1252 管道设置验证中文帮助、诊断及完整 macOS SDK 导入，输出使用 UTF-8。跨平台 CI 结果请查看 [GitHub Actions](https://github.com/wing952777/USB2Grove-Skill/actions)。

项目此前记录了 macOS + USB2Grove V1.0 + M5Unit-Fingerprint2 的实测。0.1.0 的 Windows/Linux 后端修复仍需目标系统真机验收；发布前不要将它们写为“已实测”或“三平台开箱即用”。新的 SDK 版本也需要重新验证。

本版在 macOS 上验证了完整离线安装：仅复制 `usb2grove/` 到含空格的临时路径，从无关工作目录安装；首次缺库给出诊断；导入官方 `CH341PAR_MAC.ZIP`（含内嵌 ZIP 与静态库）并本地链接成功；`doctor --no-device` 通过；重复安装保留原生库。另验证已有 dylib 的 `--library` 导入。上述检查均未枚举 USB 或执行总线读写。

## 实机验收

记录操作系统、Python 版本/架构、WCH SDK 版本、板卡版本、模块型号和电平设置。关闭网页工作台、MCP 或其他占用接口的应用。

1. 从本次完整 skill 创建全新环境并导入官方 SDK，确认 `doctor --no-device --json` 成功。
2. 插入模式 2 的 USB2Grove，确认 `doctor --require-device --json` 成功，`list` 返回两路接口。多板时人工确认物理对应关系。
3. 接入型号、地址和寄存器表已知的 I²C 模块，执行单地址 `probe` 和一项已知寄存器读取，核对读回值。
4. 接入持续输出的 UART 模块，按其波特率和帧格式运行限时 `monitor`，核对原始数据。只有用户要求测试命令收发时，才发送该模块手册里的已知命令并验证响应。
5. 拔插后重新枚举，检查无设备、设备占用与多板歧义时的提示；确认重复打开/关闭正常。

`usb2grove test` 仅用于 UART 接 M5Unit-Fingerprint2 的指定产测夹具，不能用作任意模块的通用自检。

## 发布此仓库

本目录直接作为 Git 仓库根目录，不包含父目录工程。运行 `python3 tools/build_release.py --check` 和文档列出的两组测试。只提交源码、文档及经校验的纯 Python wheel；不要提交 `.venv`、SDK 下载、导入的库或设备日志。

远程仓库为 [wing952777/USB2Grove-Skill](https://github.com/wing952777/USB2Grove-Skill)，维护者使用 `git@github.com:wing952777/USB2Grove-Skill.git`。用户通过 README 中的 HTTPS 地址获取完整仓库，再安装 `usb2grove/` 文件夹。发布时保留 wheel 与对应校验清单，版本号以 `cli/ch347/__init__.py` 为准，更新后重新运行构建与验证。
