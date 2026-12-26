# 首次安装与连接

本 skill 随包提供 USB2Grove CLI 的 Python wheel，通过本机 Python 运行。Agent 需要能够执行本机命令并访问 USB；仅在远程聊天窗口加载 skill 文本，不会获得电脑上的 USB 访问能力。

以下命令均以 **`usb2grove` skill 文件夹为当前目录**，该目录包含 `SKILL.md`、`scripts/` 和 `assets/`。如果当前目录不同，把 `scripts/setup_env.py`、`scripts/usb2grove.py` 替换为实际安装位置的绝对路径，并给含空格的路径加引号。脚本根据自身位置查找资源，不依赖原开发项目，也不要求 `usb2grove` 已在 PATH 中。

Windows 在下列命令中用 `py -3` 代替 `python3`。需要 Python 3.9 或更新版本，且带有 `venv` 与 `ensurepip`；部分 Linux 发行版需通过系统包管理器另行安装相应的 `python3-venv` 包。

## 1. 建立 CLI 环境

```sh
python3 scripts/setup_env.py
```

安装器在 skill 文件夹内创建 `.venv`，从随包的 `assets/usb2grove_cli-0.1.0-py3-none-any.whl` 离线安装 CLI，然后运行环境诊断。它不联网下载，不执行 SDK 内的安装脚本，也不修改系统 USB 权限。

公开包不附带 WCH 原生库。首次安装若提示缺少厂商库，CLI 环境会保留；继续按下一节导入库即可，不必先删除环境。缺少 wheel 表示 skill 文件不完整，应重新取得完整 skill。

## 2. 从官方 SDK 导入原生库

由用户在本机从对应官方页面下载 SDK ZIP，保留原始压缩包即可。安装器也接受已经解压的 SDK 目录。

| 系统 | 官方下载页面 | 使用的库与条件 |
| --- | --- | --- |
| macOS | [CH341PAR_MAC.ZIP](https://www.wch-ic.com/downloads/CH341PAR_MAC_ZIP.html) | 官方说明要求 macOS 11+；包内静态库支持 Intel、Apple Silicon，首次导入需要本地链接。 |
| Linux | [CH341PAR_LINUX.ZIP](https://www.wch.cn/downloads/CH341PAR_LINUX_ZIP.html) | 使用与 Python 进程架构匹配的 `libch347.so`；USB2Grove 模式 2还需要 `hidraw` 读写权限。 |
| Windows | [CH341PAR.ZIP](https://www.wch.cn/downloads/CH341PAR_ZIP.html) | 使用与 Python 进程架构匹配的 CH347 DLL；模式 2使用系统 HID 驱动。 |

示例中的路径需要替换为用户实际下载的位置：

```sh
python3 scripts/setup_env.py --sdk "/absolute/path/CH341PAR_MAC.ZIP"
```

Windows PowerShell 示例：

```powershell
py -3 scripts/setup_env.py --sdk "C:\Users\YourName\Downloads\CH341PAR.ZIP"
```

也可以指定已解压目录：

```sh
python3 scripts/setup_env.py --sdk "/absolute/path/WCH-SDK"
```

安装器寻找并检查可由当前 Python 加载的 CH347 库，再把匹配的库复制到该虚拟环境中。它会加载用户提供的原生库检查导出符号，因此应使用官方取得的 SDK，或用户已确认来源的现有库。

如果已经有匹配的动态库，可直接导入；`--sdk` 与 `--library` 二选一：

```sh
python3 scripts/setup_env.py --library "/absolute/path/libch347.dylib"
```

Linux 使用实际的 `.so` 路径，Windows 使用实际的 `.DLL` 路径。`--library` 不接受 macOS 的 `.a` 静态库；静态库所在的目录或 SDK ZIP 应传给 `--sdk`。

### macOS

已检查的官方包结构为 `CH341PAR_MAC/LIB/lib.zip`，内层文件为 `lib/libch347.a`。安装器能够读取这层内嵌 ZIP，并使用系统 `clang` 为**当前 Python 进程架构**链接出 `libch347.dylib`；不需要用户运行 SDK demo。

如果缺少 Apple Command Line Tools，或系统提示未选定可用的开发工具，先由用户安装/配置。常用安装入口是：

```sh
xcode-select --install
```

这会启动系统安装流程；由用户自行执行，或在已授权安装开发工具时执行。完成后重试 `setup_env.py --sdk ...`。也可用 `--library` 导入已有的匹配 dylib。

Apple Silicon 上原生 arm64 Python 与 Rosetta 下的 x86_64 Python 需要不同架构的库。更换用于创建环境的 Python 架构时，应重新建立专用虚拟环境并导入对应库。

### Windows

CH347T 模式 2使用系统 HID 驱动。导入 SDK 库不需要运行 ZIP 中的 `SETUP.EXE`，也不需要把 DLL 复制到系统目录。

当前已检查的官方 ZIP 中，`CH347DLL.DLL` 为 x86，`CH347DLLA64.DLL` 为 x86-64。**文件名中的 `A64` 不能用来判定 ARM64。当前没有验证可用的 Windows ARM64 原生 DLL，因此 Windows ARM64 原生 Python 暂不列为支持环境。** 安装器以实际能否加载及所需符号是否齐全判断库是否匹配。

### Linux USB 权限

USB2Grove 的 CH347T 模式 2使用 `/dev/hidraw*`。这一模式不要求安装 SDK 中的 `ch34x_pis` 内核模块；WCH 的[官方 Linux SDK 说明](https://github.com/WCHSoftGroup/ch341par_linux)区分了 HID 模式与需要厂商驱动的其他模式。

若 `doctor` 报告无 `hidraw` 读写权限，由用户或系统管理员配置规则。安装器不会自动执行以下系统修改，也不要用 `sudo` 运行日常调试命令来代替正确的权限配置。

对于使用 systemd-logind、用户已在本地桌面登录的系统，可创建 `/etc/udev/rules.d/70-usb2grove.rules`，内容限定本硬件的 VID/PID：

```udev
SUBSYSTEM=="hidraw", ATTRS{idVendor}=="1a86", ATTRS{idProduct}=="55dc", TAG+="uaccess", MODE="0660"
```

`uaccess` 向当前活动的本地会话用户授予访问权限，通常不适用于只有 SSH 会话的无桌面主机。无桌面主机可由管理员建立专用 `usb2grove` 组，把实际运行 Agent 的用户加入该组，再使用下面的规则代替桌面规则：

```udev
SUBSYSTEM=="hidraw", ATTRS{idVendor}=="1a86", ATTRS{idProduct}=="55dc", GROUP="usb2grove", MODE="0660"
```

组需要实际存在；加入组后重新登录。不要把规则扩展为 WCH 所有产品，也不要改成所有用户可写的 `0666`。

规则保存后，由管理员重新加载规则，再拔插 USB2Grove：

```sh
sudo udevadm control --reload-rules
```

容器、远程执行环境还需要主机向运行环境提供相应 USB/hidraw 节点；只在容器内改权限无法使未映射的设备出现。

## 3. 诊断软件环境与硬件连接

接入 USB2Grove，使用 USB 数据线，确认硬件处于 CH347T 模式 2，然后执行：

```sh
python3 scripts/usb2grove.py doctor --json
```

`doctor` 检查 Python、原生库并枚举 USB 接口；不扫描 I²C，也不向 UART 或 I²C 模块发送数据。重点查看：

- `environment_ready`：运行环境与原生库是否可用。
- `hardware_ready`：是否发现模式 2的 I²C、UART 两类接口，并通过已执行的权限检查。
- `checks`、`next_steps`：失败项与下一步提示。

软件环境正常但没接硬件时，默认诊断可以退出 `0`，同时返回 `hardware_ready: false`。这只表示软件检查没有错误，不表示已经验证硬件。

需要把接板检查作为验收条件时使用：

```sh
python3 scripts/usb2grove.py doctor --require-device --json
```

缺少模式 2的双接口会退出 `2`。仅检查环境、完全跳过硬件枚举时使用：

```sh
python3 scripts/usb2grove.py doctor --no-device --json
```

`--no-device` 和 `--require-device` 不能同时使用。无论哪种诊断，通过都不代表外接模块通讯已验证。多板情况下，发现两种接口也不能证明它们来自同一物理板。

**验证范围：** macOS 已有 USB2Grove V1.0 + M5Unit-Fingerprint2 的实机记录；Windows、Linux 分支尚未完成 USB2Grove 实机验收。软件测试及环境诊断不能替代对应平台的接板测试。

## 4. 连接模块并开始调试

接线前，按实物丝印分别确认 **3.3 V / 5 V 电源选择与信号电平选择**；供电档位和信号电平不能相互替代。依据目标模块手册确认供电、信号兼容性、引脚顺序和共地。I²C 需要合适的上拉；UART 核实 TX/RX 对接关系。不要猜测开关方向、允许电流，或把 TTL UART 直接接到 RS-232/RS-485 电气接口。

先列接口：

```sh
python3 scripts/usb2grove.py list --json
```

返回的每条记录是一个接口，不是一块板。按 `role` 选择 `i2c` 或 `uart`；多个候选时，以 `--path` 传入本次列出的完整路径。拔插后重新枚举，不沿用旧路径，也不按数组顺序猜配对。

在接线与目标确认后，扫描 I²C 地址：

```sh
python3 scripts/usb2grove.py i2c scan --json
```

扫描会在总线上发出地址探测。已知地址时可缩小为单地址 `probe`。以下 `0x29` 只是示例，需要替换为目标的 7 位地址：

```sh
python3 scripts/usb2grove.py i2c probe 0x29 --json
```

ACK 只证明地址有响应，不能识别模块型号。按模块手册确认寄存器和读取含义后，才能采用对应读法，例如：

```sh
python3 scripts/usb2grove.py i2c read 0x29 0x00 2 --json
python3 scripts/usb2grove.py i2c xfer 0x29 --write "00 01" --read 2 --json
```

`read` 先发送一个寄存器字节；`xfer` 示例发送两字节前缀后再读。不要在未知模块上试发这些示例。需要写入时查看 `i2c write --help` 或 `i2c xfer --help`，并按用户要求和设备协议确定数据。

UART 可先按目标波特率限时监听：

```sh
python3 scripts/usb2grove.py uart monitor --baud 115200 --duration-ms 3000 --json
```

它逐行输出非空数据块；没有数据时可能没有输出。按模块协议设置 `--baud`、`--bits`、`--parity`、`--stop`。若手册明确要求发送 `AT` 加 CRLF，可执行一次请求响应：

```sh
python3 scripts/usb2grove.py uart xfer --hex "41 54 0D 0A" --baud 115200 --json
```

这不是通用发现命令，只用于确认接受该命令的目标。文本发送不会自动追加换行；一次读取的字节也不一定正好是一帧。独立 `send`、`read` 命令会重新打开接口，单次请求响应优先使用 `xfer`。复杂多轮会话需按模块协议处理。

普通调试不执行 `test`；它用于已确认接有 M5Unit-Fingerprint2 的专用产测夹具。

## 5. 常见失败

| 现象 | 处理 |
| --- | --- |
| 提示环境尚未安装 | 用当前 skill 的 `scripts/setup_env.py` 创建环境，或检查 `USB2GROVE_VENV` 是否指向正确环境。 |
| 缺少原生库、库架构不匹配、导出符号缺失 | 从对应官方 SDK 重新导入；核对操作系统与 Python 进程架构。文件名相同不代表 ABI 相同。 |
| 已导入库，但仍加载别处的库 | 检查 `CH347_LIB`。它会覆盖默认搜索路径；如果是旧配置，清除此变量后重试。 |
| `environment_ready: true`，`hardware_ready: false` | 检查 USB 数据线、模式 2、连接及权限；重新拔插后运行 `doctor --require-device`。 |
| Linux 提示权限不足 | 使用上面限定 VID/PID 的规则，重新登录或拔插后再检查。 |
| `DEVICE_BUSY` | 关闭占用接口的网页、MCP、串口工具或另一个 CLI 进程，再重新枚举。 |
| I²C 扫描为空或没有 ACK | 核对供电、共地、SDA/SCL、信号电平、上拉、7 位地址与模块状态；扫描退出 `0` 仍可能没有设备。 |
| UART 无数据或乱码 | 核对接线、供电、波特率与帧格式；确认模块是否主动输出，或需要已知协议请求。 |
| 写入失败、超时、部分写入 | 先核对目标状态；错误不保证设备没有收到数据，不要盲目重发。 |

一般命令退出 `0` 表示命令完成，`1` 表示事务或产测失败，`2` 表示参数、选择或环境错误，`130` 表示用户中断。普通失败查看 `error.code`、`error.message`；`doctor` 则查看 `checks` 和 `next_steps`。UART 底层读取可能阻塞，限时时长不等于硬实时保证。

## 6. 自定义环境、更新与卸载

skill 安装位置不可写，或希望将运行文件放到专用目录时，可指定虚拟环境位置：

```sh
python3 scripts/setup_env.py --venv "/absolute/path/usb2grove-venv" --sdk "/absolute/path/WCH-SDK.zip"
export USB2GROVE_VENV="/absolute/path/usb2grove-venv"
python3 scripts/usb2grove.py doctor --json
```

`--venv` 是安装器参数；启动器通过 `USB2GROVE_VENV` 找自定义环境，没有 `--venv` 参数。也可先设置该环境变量，再运行安装器。推荐使用绝对路径，并让实际运行 Agent 的进程也能看到该变量；只在另一个终端里设置不会影响已经启动的 Agent。

Windows PowerShell 对应示例：

```powershell
$env:USB2GROVE_VENV = "C:\Users\YourName\usb2grove-venv"
py -3 scripts/setup_env.py --sdk "C:\Users\YourName\Downloads\CH341PAR.ZIP"
py -3 scripts/usb2grove.py doctor --json
```

更新完整 skill 后重新运行安装器；若库检查失败，使用原来的官方 SDK 再导入一次。不同 Python 大版本或架构之间不复用虚拟环境。

卸载时，先停止使用该环境的命令。若只卸载默认运行环境，删除**这个 skill 内的 `.venv`** 即可；若也不再使用 skill，再删除安装的**单个 `usb2grove` skill 文件夹**。不要删除整个 `skills` 目录。自定义环境只在确认其为本 skill 专用时删除，并清理相应 `USB2GROVE_VENV` 配置。用户自行添加的 udev 规则或组成员关系由管理员按需单独撤销，删除 skill 文件不会撤销这些系统配置。
