# TTLX Studio v1.0.0

首个公开开源版本。TTLX Studio 是一个 Windows 练习辅助桌面工具：**Rust（egui / eframe）原生界面 + Python Agent**，所有数据从空白开始，由使用者自行配置和积累。

> 仅用于练习 / 模拟模式与错题复盘，请勿用于真实计分考试。

## 下载

- **Windows x64 便携包**：`TTLX-Studio-v1.0.0-windows-x64.zip`
  - 解压后保留整个文件夹，运行 `bin\ttlx-studio.exe`。
  - 需要 Python 3.10+ 且在 `PATH` 中可用；不需要 `pip install` 任何运行时依赖。
  - 便携包内含已编译前端、Python 后端、Rust 源码、测试与文档，可直接修改。
- **源代码**：GitHub 自动生成的 Source code (zip / tar.gz)，或 `git clone https://github.com/qiuxi903/TTLX-studio.git`
- 校验文件：`SHA256SUMS.txt`

## 亮点

- **空白起步**：仓库与发行包不含题库、AI 缓存、运行历史、截图或 API Key。没有旧版历史目录时，首次启动会自动创建空题库并可正常工作。
- **AI 自动入库**：每道 AI 成功解出的新单选题立即写入 `data/questions.json`，重启、删缓存、选项乱序后仍可离线复用；AI 来源有明确标记。
- **完整流程**：扫描题目 → 本地题库 / AI 补漏 → 写入客户端 → 落盘回读校验 → Markdown 报告。
- **原生客户端读取**：Win32 `WM_GETTEXT` 优先读取 RichEdit 题干与 A–D 选项（UIA 为后备）；扫描仅点击一次题号 1，其余通过 F2 切题。
- **可追溯**：每次运行保存 `run.json`、`scan.json`、`answers.json`、`answer-run.json`、`verify.json`、`report.md` 于 `runs\<run_id>\`。
- **工具箱**：Edge 练习兼容保护（挂起 / 恢复 `TTStuentExam`）；TTLX 配置 Base64/gzip/BinaryFormatter 解码、编辑、备份与回读校验。
- **WLKS MySQL 实操**：读取当前题、db_bus 九步参考解答、二次确认后应用、执行后校验、SQL 练习台。
- **零外部运行时依赖**：进程枚举 / 暂停用标准库 `ctypes`；`comtypes 1.5.1` 与 `PyMySQL 1.2.4` 内置并附 MIT 许可证。

## 首次使用

1. 解压发行包，启动 TTLX Studio。首次启动时 `data/bank.json` 与 `data/questions.json` 为空题库。
2. 在「设置」中填写自己的 OpenAI 兼容接口：接口地址、模型、API Key；点「测试 AI 连接」后保存。
3. 进入客户端的可重答单选题练习卷，在「智能答题」选择「题库优先 + AI 补漏」或「仅 AI 解题」。
4. 成功解出的新题会自动收录；之后可使用「仅本地题库」离线作答。

详细说明见 [README.md](../README.md)。

## 数据与安全

- `data/config.json` 在本机以明文 JSON 保存设置与 API Key，**不会**写入日志、报告或仓库；发布前请确认没有误提交 `data/` 与 `runs/`。
- 项目已通过 `.gitignore` 排除 `data/*`（保留 `data/README.md`）、`runs/`、`rust-ui/target/` 与编译后的 `bin/*.exe`。
- 旧版题库导入必须显式设置 `TTLX_LEGACY_DIR`；默认不会扫描相邻目录或导入机器上的历史数据。
- 启用 AI 后，题干与选项会发送给你配置的 AI 服务，请自行确认隐私条款。
- Edge 练习保护会实际挂起练习客户端进程，正常退出会恢复；仅在允许的练习环境中使用。

## 验证

- Windows 10/11 开发机、Python 3.14.2：`python -m pytest -q` → **60 passed, 3 skipped**。
  - 跳过项为真实练习 MySQL 临时库集成测试（服务未运行）以及需要客户端 `TTLX.Model.dll` + 32 位 PowerShell 的落盘回读测试。
- 测试使用合成题库夹具与临时目录，不依赖私有题库。
- 空白数据验证：`python -S -m ttlx_agent status` 在无旧版题库目录的临时 `TTLX_HOME` 下退出码 0，自动创建空 `bank.json` / `questions.json`，题库统计为 0。
- Rust 前端与原发布二进制一致（`bin\ttlx-studio.exe`，版本 1.0.0）；本版改动集中在 Python 空题库兼容、测试与文档。

## 已知边界

- 仅支持 Windows；客户端自动化依赖当前版本的 WinForms / UIA 控件布局，客户端大改版后可能需要调整 `automation.py`。
- 自动作答仅支持 A–D 单选题；操作题需自行完成。
- AI 答案可能出错，解析仅供复习；AI 来源记录带 `origin=ai` 标记。
- 点击后无新写入且无历史映射时仅标记「待确认」，不会伪报通过。
- TTLX 配置编解码仅覆盖 `BinaryFormatter(List<string>)` 的已验证布局。

## 许可证

[MIT](../LICENSE)。内置第三方组件保留各自许可证。
