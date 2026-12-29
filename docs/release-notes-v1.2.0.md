# TTLX Studio v1.2.0 · Windows x64 便携版（无需 Python）

从这一版开始，官方 Windows 便携包**自带 Python 运行时**：在干净的教学一体机 / 希沃白板等只有 Windows 的设备上，解压整个包即可直接启动，无需先安装 Python、pip 或任何测试环境。

> 仅用于练习 / 模拟模式与错题复盘，请勿用于真实计分考试。

## 新增

- **内置官方 CPython 3.12.10（embed-amd64）**：放在程序根目录 `python\`，`python\python.exe` 与 stdlib、DLL 一起随包携带。便携包不使用系统 Python、不写系统 PATH、不需要管理员权限。
- **已配置嵌入式 `.pth`**：`python312._pth` 加入 `..`，让内置解释器直接看到同级 `ttlx_agent`；`comtypes`、`PyMySQL` 继续从 `ttlx_agent\_vendor` 加载，无需 pip install。
- **可复现的便携打包脚本**：[`scripts/build_portable.py`](../scripts/build_portable.py) 会校验官方 Python embed ZIP 的 SHA-256、安全解压、配置 `.pth`、用纯内置运行时做导入探测、拒绝打包用户 `data\*.json` / `runs\`，最后生成 ZIP + 逐文件清单。
- **包内说明**：新增 `README-PORTABLE.txt`、`PORTABLE-MANIFEST.json` 与 [docs/portable.md](portable.md)，说明正确解压、空白题库、数据迁移与故障自查。
- **启动错误更明确**：若便携包被拆散/只拷了 exe 导致无法启动 Agent，Rust 会提示应完整包含 `python\python.exe`、`ttlx_agent\`、`bin\ttlx-studio.exe`。

## 包含的既有功能

- TTLX 学生端 MySQL 做题页 UI Automation 读取，WLKS 兼容回退，翻题后仍准确选择当前活动面板。
- MySQL 一键写入：数据库 SQL 与答题文件都要写入；补全的触发器/存储过程文件自动执行到数据库，并通过 `information_schema` 回读校验对象；AI 提示词包含原模板。
- 智能答题、题库、AI 自动收录、Edge 保护、配置编解码等全部本机功能。AI 解题仍需在“设置”填写自己的 API Key；MySQL 实操仍需相应的本地 MySQL 服务（内置 Python 不等于内置 MySQL）。

## 验证

- 在**清空系统 Python 的 PATH / PYTHONPATH** 的隔离目录解压便携包，仅用包内 `python\python.exe -S -m ttlx_agent status`：Python 3.12.10、Agent v1.2.0 正常启动；空数据目录首次运行自动建立空题库。
- 从隔离解压目录用 CUA 启动 `bin\ttlx-studio.exe`，子进程实际为包内 `...\python\python.exe`，bridge 日志出现 `version=1.2.0`，窗口正常关闭。
- Python 全量回归测试：**80 passed, 3 skipped**（Python 3.14，2026-12-29）；Rust `cargo build --release --locked` 成功；详见 CHANGELOG。

## 数据提醒

公开便携包不携带题库、AI 缓存、运行历史、截图或 API Key。首次在希沃等新设备上题库为空是正常的；需要带到多台设备时，只复制自己的 `data\questions.json`、`data\bank.json`、`data\ai_cache.json` 等数据文件，**不要把含明文 API Key 的 `config.json` 发到公共电脑或上传到 GitHub**。

## 升级

1. 关闭正在运行的旧版 TTLX Studio。
2. 将 `TTLX-Studio-v1.2.0-windows-x64-portable.zip` **完整解压**到新的可写目录。
3. 运行 `bin\ttlx-studio.exe`。如需沿用旧数据，只把确认过的 `data\` / `runs\` 数据复制进新包，不覆盖程序文件。
