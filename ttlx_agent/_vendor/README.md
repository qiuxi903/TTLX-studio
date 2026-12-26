# TTLX Studio 内置的纯 Python 依赖

此目录随项目分发，由 `ttlx_agent/__init__.py` 自动加入模块搜索路径，不需要执行
`pip install`，也不写入用户的全局 `site-packages`。

| 包 | 版本 | 用途 | 许可证 |
| --- | --- | --- | --- |
| [comtypes](https://pypi.org/project/comtypes/) | 1.5.1 | 调用 Windows UI Automation，读取天天乐学界面 | MIT，见 `comtypes-1.5.1.dist-info/licenses/LICENSE.txt` |
| [PyMySQL](https://pypi.org/project/PyMySQL/) | 1.2.4 | 连接本地练习 MySQL | MIT，见 `pymysql-1.2.4.dist-info/licenses/LICENSE` |

两个发行包均为 `py3-none-any` 纯 Python wheel，从清华 TUNA PyPI 镜像安装后复制到此目录。
`bin/clear_comtypes_cache.exe` 是 comtypes 的可选命令行包装器，运行本工具不需要，已移除。

`comtypes/gen/` 是 comtypes 在 Windows 上根据系统自带的 UI Automation 与 stdole 类型库生成的绑定。
已预先生成并随项目携带，避免首次离线启动时才写缓存；请勿手工编辑。

进程枚举、暂停与恢复已经改用 Python 标准库 `ctypes` 直接调用 Windows API，代码在
`ttlx_agent/winproc.py`，不再使用或分发 `psutil`。
