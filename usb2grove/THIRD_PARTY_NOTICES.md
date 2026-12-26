# Third-party runtime libraries

The skill, installer and Python CLI are provided under the MIT license in `LICENSE`.
The public CLI wheel contains Python source only. It does not contain WCH binaries,
SDK headers, SDK examples, or SDK archives.

Hardware access uses the CH347 application libraries provided by
Nanjing Qinheng Microelectronics Co., Ltd. (WCH). Their copyright and applicable
terms remain with WCH. This repository's MIT license does not relicense them.

Obtain the appropriate SDK from the official download pages:

- Windows: https://www.wch.cn/downloads/CH341PAR_ZIP.html
- Linux: https://www.wch.cn/downloads/CH341PAR_LINUX_ZIP.html
- macOS: https://www.wch-ic.com/downloads/CH341PAR_MAC_ZIP.html

`scripts/setup_env.py --sdk PATH` imports a user's local SDK into the local
environment. On macOS it can link `libch347.a` into a dylib using Apple's command
line tools. It does not execute SDK scripts or driver installers. Imported files
and generated libraries are runtime artifacts; keep them outside release commits.
Retain the original SDK and its accompanying terms for the version you obtained.

Python, pip, operating-system libraries and Apple developer tools are installed
separately and remain subject to their respective licenses. They are not bundled
in this repository.
