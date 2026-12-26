# USB2Grove CLI 0.1.0

本目录是独立 CLI 源码，提供 `usb2grove` 命令和 `ch347` Python API。需要 Python 3.9+，运行时只使用 Python 标准库。发布包名为 `usb2grove-cli`，不要通过 `pip install ch347` 猜测安装来源。

本仓库的 `usb2grove/` skill 已附带由本目录构建的离线 wheel。推荐按仓库根目录 README 使用 skill 安装器；它会创建隔离环境，并导入用户从 WCH 获取的官方 SDK。wheel 本身不含原生库。开发者也可运行 `python -m pip install ./cli`，再用环境变量 `CH347_LIB` 指定匹配的动态库。

```sh
usb2grove doctor --json
usb2grove doctor --require-device --json
usb2grove list --json
usb2grove i2c scan --json
usb2grove uart monitor --duration-ms 3000 --hex --json
```

`doctor`、`list` 不发送模块数据。`doctor --no-device` 只验证运行库；默认模式允许未连接硬件，检查 `hardware_ready` 字段；`--require-device` 要求发现模式 2 的 I²C、UART 接口。只有实际按模块协议读写成功才能证明模块工作正常。

I²C 支持 7 位地址、寄存器读写、纯读、纯写、多字节前缀及重复起始。UART 支持帧格式设置、文本/HEX 收发和监听；单次读取不是完整协议帧的保证。需要持久连接、自定义帧解析时使用 SDK。

```python
import ch347

interfaces = ch347.list_devices()
for item in interfaces:
    print(item.path, item.role)

# 用本次枚举得到的 I²C path 替换 selected_path；先确认目标与协议。
# with ch347.open(selected_path) as link:
#     link.i2c.configure(speed=100_000)
#     data = link.i2c.read_register(0x29, 0x00, 2)
```

macOS 标识为 `mac:...`，Linux 为 `/dev/hidrawN`，Windows 分别为 `win:uart:N`、`win:i2c:N`（两类索引空间不同）。不要硬编码路径或按顺序配对多板接口。每次拔插后重新枚举。

支持状态：macOS + USB2Grove V1.0 有既有实测记录；Windows/Linux 的后端修复有模拟测试，仍待实机验收。Windows 原生 ARM64 Python 需要真正 ARM64 的 WCH DLL，常见 `CH347DLLA64.DLL` 实际是 x86-64。硬件模式 2 使用系统 HID；Linux 另需 `hidraw` 读写权限。具体安装与排错见仓库 `usb2grove/references/setup.md`。

从本目录运行无硬件测试：

```sh
python -m unittest discover -s tests
```

普通命令 `--json` 输出单个 JSON；`uart monitor --json` 为 JSON Lines。退出码：0 完成，1 事务失败，2 参数/选择/环境错误，130 中断。`doctor` 失败返回 2；`list` 或 `scan` 返回空列表仍可为 0。不要将空扫描视作模块验收通过。
