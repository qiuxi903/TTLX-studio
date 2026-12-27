# Changelog

本项目遵循语义化版本。

## [1.0.1] - 2026-12-27

### 修复

- **不再因 MySQL 工具误弹窗**：进入「MySQL 实操」页面只刷新状态，不再自动读取 K_CLIENT 题目；未打开 `C:\WLKS\K_CLIENT.EXE` 时不会弹出「操作失败 / WLKS 读取失败」。手动点击「读取当前题目」时，K_CLIENT 未启动只在页面内提示，不弹 Toast。
- **错题本 / 试题解析页不再被当成考试页**：识别「错题本」「错题训练」「试题解析」「答案和解析」等查看页面（窗口标题、标签、按钮、UIA automation id），扫描和作答都会在点击前中止；不会把错题页文本交给 AI，不会自动点选，也不会写入题库。
- 扫描被查看页拦截时，运行记录标记为 `error` 并记录原因；不会产生 `answers.json` 或 AI 学习记录。

### 验证

- Windows / Python 3.12：新增 3 个回归测试，相关测试 17 passed。
- 完整测试：64 passed, 1 skipped；另有 1 项 `test_real_native_suspend_and_resume_on_dummy_process` 在当前环境失败（Windows 进程挂起 API 未冻结子进程，非本版改动路径），详见发布说明。

[1.0.1]: https://github.com/qiuxi903/TTLX-studio/releases/tag/v1.0.1

## [1.0.0] - 2026-12-27

首个公开开源版本。

### 新增

- **干净起步**：无旧版 `ttlx-choice-helper` 数据时自动创建空题库并可正常启动；旧版导入必须显式设置 `TTLX_LEGACY_DIR`，不会自动读取相邻目录；AI 成功解出的单选题自动保存到 `data/questions.json`，断网 / 重启后仍可复用。
- **统一题库**：按题目组织、同题多来源合并、同题干不同答案变体保留、MySQL 实操题与 AI 收录题在重建时保留。
- **完整桌面端**：Rust（egui / eframe）六个页面，Python Agent 通过 JSON Lines 驱动。
- **智能答题**：Win32 原生快读题干与选项（UIA 后备）、F2 顺序扫描、逐题点击一次、落盘回读校验、可追溯的运行产物与 Markdown 报告。
- **AI 解题**：OpenAI 兼容接口、结构化答案 / 解析 / 速记、缓存、重试、推理模型 token 自适应与错误熔断。
- **工具箱**：Edge 练习保护；TTLX 配置 `Base64 → gzip → BinaryFormatter(List<string>)` 编解码与安全写回。
- **WLKS MySQL 实操**：只读读题、9 步 db_bus 参考解答、二次确认应用、14 项执行后校验、SQL 练习台。
- **开源整理**：源码与发行包不含题库、AI 缓存、运行历史、截图或 API Key；依赖 `comtypes` / `PyMySQL` 内置；测试改为自包含合成夹具。

### 验证

- Windows / Python 3.14：60 passed, 3 skipped（跳过真实 MySQL 集成测试与需要客户端 `TTLX.Model.dll` 的落盘回读测试）。
- 空白数据首次启动：自动生成空 `bank.json` / `questions.json`，`python -S -m ttlx_agent status` 退出码 0。
- 源码发行包与 GitHub Release 的 Windows 便携包均不包含 `data/*.json`、`runs/`、API Key 或历史运行数据。

[1.0.0]: https://github.com/qiuxi903/TTLX-studio/releases/tag/v1.0.0
