# TTLX Studio Windows 便携版（内置 Python）

`TTLX-Studio-v1.5.1-windows-x64-portable.zip` 是**自带运行时的完整便携包**：  
在只有 Windows 10/11 x64、没有安装 Python、没有 pip、没有开发/测试目录的电脑上，解压后即可运行。

## 包里有什么

```text
TTLX-Studio-v1.5.1-windows-x64-portable/
├─ bin\ttlx-studio.exe           Rust 原生界面
├─ python\python.exe             官方 Python 3.12.10 embed-amd64（已配置 python312._pth）
├─ ttlx_agent\                   TTLX Agent；运行时依赖已 vendored 在 _vendor\
├─ data\README.md                空白数据目录说明（不包含任何用户题库/Key）
├─ README-PORTABLE.txt           解压后先看的使用说明
├─ PORTABLE-MANIFEST.json        逐文件 SHA-256、Python 版本与运行时来源哈希
└─ README.md / CHANGELOG.md / LICENSE / docs\ ...
```

## 启动

1. **把整个 ZIP 解压**到可写目录，例如 `D:\TTLX-Studio`。不要直接在压缩包里双击，也不要只复制 `ttlx-studio.exe`。
2. 运行 `bin\ttlx-studio.exe`。
3. 总览页应显示“Python Agent 在线”，版本页会同时显示内置 Python 的版本；首次启动在包内的 `data\` 自动生成空题库和默认设置。

启动器会依次尝试：`TTLX_PYTHON` → 程序目录内 `venv` / `python\python.exe` → PATH 的 `python` → 当前用户的 Python310–313 → `py -3`。便携包总会优先命中自带的 `python\python.exe`。

## 常见问题

- **能不能只拷 exe？** 不能。Rust 前端、`ttlx_agent\` 和 `python\` 必须一起保留；缺任何一块都可能表现为 Agent 启动失败或 Agent 已退出。
- **为什么题库是空的？** 公开便携包按设计不携带任何个人题库、AI 缓存、运行记录和 API Key。Agent 在线时空白题库是正常的首次状态；要带自己的历史数据，请另行复制确认过的 `data\ttlx.db`（v1.5.0 起）。从旧版升级时把旧的 `data\questions.json`、`data\bank.json`、`data\ai_cache.json` 放到 `data\` 下首次启动即可自动迁移（原文件保留为备份）。不要把含明文 API Key 的 `config.json` 发到公共电脑或上传。
- **AI / MySQL 功能呢？** 界面、题库、编解码、Edge 保护等本机工具不需要联网；AI 解题需在“设置”中填写自己的接口与 API Key；MySQL 实操需要本机有相应的练习 MySQL 服务。内置的是 Python，不会自动安装或启动 MySQL。
- **会修改系统 Python 吗？** 不会。便携包只用自带的 `python\python.exe`，不需要管理员权限或修改系统 PATH；建议放在可写目录，避免 Program Files 的权限限制。
- **解压后仍失败怎么办？** 确认整个包已完整解压，查看总览页红色报错，并保留 `data\bridge.log`。可执行 `python\python.exe -S -m ttlx_agent status` 做自检。

## 重新打包（开发者）

`scripts/build_portable.py` 用 Python 标准库即可重新组装便携包。需要先构建 `bin\ttlx-studio.exe`，并准备官方 `python-3.12.10-embed-amd64.zip`：

```powershell
python scripts/build_portable.py `
  --python-embed-zip "$env:TEMP\python-3.12.10-embed-amd64.zip" `
  --output "..\dist\TTLX-Studio-v1.5.1-windows-x64-portable.zip"
```

脚本会校验运行时 ZIP 的 SHA-256（`4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3`）、解压官方 embed-amd64、在 `python312._pth` 加入 `..` 使嵌入式解释器能看到同级 `ttlx_agent`，做一次只依赖内置运行时的导入探测，并拒绝打包 `data\*.json` / `runs\`。可用 `--expect-python-sha256` 指定升级后新运行时的预期哈希。
