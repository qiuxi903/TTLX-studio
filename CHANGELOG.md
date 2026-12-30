# Changelog

本项目遵循语义化版本。

## [1.7.2] - 2026-12-31

### 变更

- **重排「AI 调用 → 站点与模型」**：放弃 v1.7.1 的裸四列，改为「左侧站点列表卡片 + 右侧分块卡片」，每块有独立边界：
  - 上方一张「站点设置」卡片：超宽窗口（可用宽度 ≥1180）把站点名称 / 服务商 / 接口地址放在同一行，其次温度 / 超时 / 流式，最后操作按钮；1360 宽度分两行，窄窗口逐项堆叠；
  - 下方「API Key」与「模型」各为独立浅色卡片，可用宽度 ≥640 时并排，否则上下堆叠；
  - 共享组件新增 `l_section`（浅色分块卡片样式）。
- 「站点与模型」页签隐藏顶部 4 张调用统计卡（统计只属于「实时调用」与「调用历史」两个页签），管理页可用高度更大；1920×1000 下站点设置、Key、模型一屏可见。
- 去掉站点设置操作行里重复的「当前启用站点」标签。
- 命名与侧边栏位置沿用 v1.7.1：AI 调用，位于工具箱下方、设置上方。

### 验证

- Python 全量：**105 passed, 3 skipped**。
- Rust `cargo build --release --locked` 成功；exe 与便携包哈希见发行说明。
- 临时截图钩子（验证后移除）检查 1920×1000、1360×860 两种宽度下的分块卡片布局；1920 下模型「添加 / 更新」行在一屏内。

[1.7.2]: https://github.com/qiuxi903/TTLX-studio/releases/tag/v1.7.2

## [1.7.1] - 2026-12-30

### 变更

- **「AI 监控」更名为「AI 调用」**：侧边栏位置从「智能答题」下方移到「工具箱」下方、设置上方；页头标题、总览与设置页的入口按钮、日志文案同步改名。功能（实时思考日志、token / 耗时、调用历史、站点 / Key / 模型管理）完全不变。
- **「站点与模型」按窗口宽度自适应分栏**：超宽窗口（≥1500）为四栏「站点列表 / 站点设置 / API Key / 模型」，宽窗口（≥940）为三栏「站点列表 / 设置 + Key / 模型」，窄窗口回到两栏堆叠。1920 宽度下管理页基本可以一屏放完，不再需要长距离滚动。
- 放宽站点、Key、模型各行的内边距、行距与按钮尺寸；模型行改为「名称 + 默认/设为默认/删除」同一行、单价单独一行，Key 行的启用 / 删除不再紧贴掩码文字。

### 验证

- Python 全量：**105 passed, 3 skipped**。
- Rust `cargo build --release --locked` 成功；exe 5,231,616 字节，SHA-256 `2ee2509ac82b5e13b329688c2d975212f958d289b01bf38e65e026b5d2679b6e`。
- 临时截图钩子（验证后移除）检查 1920×1000（四栏）、1360×860（三栏）、1120×720（两栏）三种布局与侧边栏新顺序，无溢出、遮挡或异常字距。
- 便携包 `TTLX-Studio-v1.7.1-windows-x64-portable.zip` 构建与校验见发行说明。

[1.7.1]: https://github.com/qiuxi903/TTLX-studio/releases/tag/v1.7.1

## [1.7.0] - 2026-12-30

### 变更

- **重做「智能答题」「AI 监控」「MySQL 实操」三个工作页的整体布局**。本次只调整界面与交互结构，扫描 / 解题 / 写入 / 校验 / 报告的状态机、bridge 命令与 Python 后端保持不变。
  - 统一页面骨架：顶部一个紧凑工具栏（标题与主操作在右上角，模式切换改为分段控件，分步操作单独一行），正文使用自适应双栏填满窗口剩余高度，不再是一摞固定高度的卡片。
  - 智能答题：作答队列改为两行式可点击条目（题号 / 答案 / 来源 / 校验 + 题干），选中态带左侧强调条；「题目详情」与「运行日志」合并为右侧页签，日志不再占用底部固定高度。
  - AI 监控：拆为「实时调用 / 站点与模型 / 调用历史」三个子页；顶部保留当前站点摘要与 4 张统计卡；实时调用的思考过程与回答内容并排显示；站点管理改为左侧站点列表 + 右侧设置表单 + Key / 模型双栏；调用历史改为左列表右详情，用途筛选改为分段控件。
  - MySQL 实操：工具栏集中客户端 / MySQL 状态、解题模式与五步操作；写入确认、写入结果、回读校验与报告卡片统一移到解答栏顶部，操作后无需滚动即可看到反馈；左题右答各用独立滚动区。
  - 窄窗口（1120×720）修正卡片高度计算（按外框而非内容高度），三个页面不再溢出窗口；侧栏在高度不足时改用单行提示，避免文字被截断。
- 新增共享布局组件 `light_ui_kit.rs`：面板、分段控件、空状态、双栏、文本块与紧凑行按钮，三个页面共用同一套间距与控件样式。

### 测试与验证

- Python 全量：**105 passed, 3 skipped**（本次只改 Rust 界面，版本断言同步到 1.7.0）。
- Rust `cargo build --release --locked` 成功；exe 5,222,912 字节，SHA-256 `c4905c24e05c1f547e360c054ed67bb85854a0c96a271ae70937da7f90b52867`。
- 用临时探针通过 egui 视口截图读取真实 GL 帧缓冲（验证后已移除探针），逐页检查 1360×850 与最小 1120×720：智能答题（详情 / 日志）、AI 监控（实时 / 站点与模型 / 调用历史）、MySQL 实操均无溢出、遮挡或异常字距。
- 隔离实例启动最终 exe：进程存活、无 stderr、`data\bridge.log` 记录 `version=1.7.0`，正常关闭。

[1.7.0]: https://github.com/qiuxi903/TTLX-studio/releases/tag/v1.7.0

## [1.6.0] - 2026-12-30

### 新增

- **独立「AI 监控」页**（侧边栏位于「智能答题」下方）：不做聊天，专注自动答题与 MySQL 解析的 AI 调用观测。
  - 实时思考日志：流式显示模型返回的 `reasoning_content`（思考过程）与最终回答；推理模型与普通模型都能看到耗时、首 token 时间。
  - 用量统计卡片：累计调用 / 成功 / 失败 / 今日调用、输入 / 输出 / 思考 / 合计 token、平均耗时、可选费用估算（按站点模型填写的每百万 token 单价）。
  - 调用历史：每次 AI 调用（自动答题、MySQL 解析、连接测试）都记录时间、站点、模型、用途、状态、耗时、首 token、token、费用、思考全文与回答全文；支持按用途筛选、查看详情、清空。
  - 思考日志与调用记录保存到本地 SQLite `ai_calls` 表（schema v2，自动建表，保留最近 1000 条），不上传。
- **完整的多站点 / 多 Key / 多模型管理**（AI 监控页内）：
  - 站点：新建、编辑、删除、切换当前站点；每个站点独立配置服务商、Base URL、温度、超时、流式开关。
  - Key：每站点可保存多个 API Key，可添加、启用、删除；所有 Key 在界面与接口中只显示掩码提示，绝不回显明文。
  - 模型：每站点维护多个模型，可设为默认、删除、添加 / 更新；支持为每个模型填写输入 / 输出单价（每百万 token），用于估算费用。
  - 一键「获取模型列表」：请求 OpenAI 兼容 `GET /models`，自动合并到站点模型；对 Ollama 自动回退 `/api/tags`；`stream_options` 被拒时自动去掉后重试。
- **流式 AI 调用层**：`chat_completion` 支持 SSE 流式（`stream: true` + `include_usage`），增量事件 `ai_call_start / ai_reasoning_delta / ai_content_delta / ai_usage / ai_call_end` 经 bridge 推送到界面；保留非流式回退、推理截断自动提高 `max_tokens`、重试与致命错误处理。提供商未返回 usage 时按字符启发式估算并标注「估算」。
- **设置页调整**：AI 配置改为显示当前站点摘要 + 测试连接 + 一键跳转「AI 监控 / 管理」；默认解题策略保持不变。旧版单站点 `config.json` 首次加载自动迁移为「默认站点」，旧字段与 `config.ai` 扁平访问保持兼容。
- 新增 bridge 命令：`ai_config / ai_site_save / ai_site_delete / ai_site_activate / ai_key_add / ai_key_delete / ai_key_activate / ai_key_rename / ai_model_add / ai_model_delete / ai_model_activate / ai_models_fetch / ai_calls / ai_stats / ai_call_detail / ai_calls_clear`；`status.ai` 增加当前站点与调用统计。

### 验证

- Python 全量测试：**105 passed, 3 skipped**（新增 `tests/test_ai_monitor.py` 8 项：多站点迁移与 Key 掩码、SSE 流式思考/usage/费用/落库、`stream_options` 回退、非流式回退、模型列表、Agent 管理接口、真实 Agent + 本地 SSE 端到端事件与记录、bridge 管理命令）。
- Rust `cargo build --release` 成功；exe 5,202,432 字节，SHA-256 `2d1cb8bf228d3adabc7989d91edfaad0e95987b099096066ae2bd285924eb23d`。
- 用 egui 离屏渲染检查 1360×860 与 1136×759 的 AI 监控页（顶部实时区、站点/Key/模型管理、调用历史与详情）及设置页，布局正常、无重叠。

[1.6.0]: https://github.com/qiuxi903/TTLX-studio/releases/tag/v1.6.0

## [1.5.2] - 2026-12-30

### 新增

- **程序内矢量 Logo**：侧边栏品牌区与「关于」页版本横幅改用新的 TTLX Studio Logo（蓝紫渐变圆角方块、白色圆角 T、AI 星芒）；窗口标题栏与任务栏图标也替换为该 Logo。
- **Logo 资源内嵌**：SVG 源文件放入 `rust-ui/assets/`，同时把 256×256 与 640×200 的透明 PNG 通过 `include_bytes!` 编进 Rust 二进制，运行时不需要额外图片文件，便携包也不会多出图标文件；关于页与侧边栏共用同一张 256px 纹理。

### 验证

- 默认窗口（1376×899）下抓图检查：侧边栏 40px Logo、关于页 54px Logo 清晰且比例正确，窗口标题栏图标已变为蓝色 T 标识；最小窗口（1136×759）下侧边栏 Logo 正常。
- Python 全量：**97 passed, 3 skipped**（本版只改 Rust 界面与字体资源）。
- Rust `cargo build --release` 成功；exe 4,980,736 字节，SHA-256 `1b2c3c4546e82912d74eb03742f712497653ff7261bae0f5d3a7671de6ffee15`。

[1.5.2]: https://github.com/qiuxi903/TTLX-studio/releases/tag/v1.5.2

## [1.5.1] - 2026-12-30

### 修复

- **窄窗口下题库详情页按钮遮挡 chips**：右侧详情头部的 `已保存解答 · 离线可套用` 等标签与「编辑 / 删除」按钮原来共用一行（`with_layout(right_to_left)` 嵌套在 `horizontal_wrapped` 中，剩余宽度不足时向右对齐的按钮向左溢出覆盖标签）。现在标签独占一行（可换行），「删除 / 编辑」按钮改为单独一行，任何窗口宽度下都不再重叠。
- **两栏页面长文本被两端对齐拉成异常字间距**：「答题文件夹：…」等长文本原来位于 `ui.columns` 内，egui 的 `columns` 使用 `Layout::top_down_justified`，换行文本会被横向拉伸成「答 题 文 件 夹」的字距。新增 `l_columns`（非两端对齐的等宽分栏），题库 / 智能答题 / MySQL / 总览 / 工具箱全部改用；「答题文件夹」改为标签与路径分行显示。
- **题库工具栏「上一页 / 下一页」视觉顺序颠倒**：从右到左布局中的加入顺序反了；工具栏改为普通从左到右换行布局，顺序为「筛选结果 / 上一页 / 第 x / y 页 / 下一页」；全选 / 批量删除独立一行。
- **题库顶部卡片拥挤**：标题统计、搜索框 / 搜索 / 清空搜索 / 刷新 / 重建题库、类型筛选与提示改为三行可换行布局，窄窗口下不再与按钮或统计文字挤在一起。
- **顶栏状态 chips 与标题/副标题相互挤压**：状态标签移到标题下方独立一行，右对齐并保持一行高度；页面正文不再被挤到可视区外。
- **MySQL / 智能答题顶部按钮**：主按钮从嵌套的右对齐改为随行换行布局，窄窗口下不会盖住左侧控件；MySQL 提示文字单独占一行。
- **信息行 / 运行记录文字溢出**：`l_info_row` 的标签列由 92px 加宽到 104px，标签与值都按实际可用宽度测量截断（超长路径显示 `…`），不再压到相邻卡片；总览「最近运行」消息截断从 44 字缩短为 26 字，避免挡住「打开报告」。
- **About 页标签被误截**：按实际字宽截断后「Python 运行时」等标签完整显示。

### 验证

- 在 1376×899（默认）与 1136×759（最小）两种窗口尺寸下，用 `PrintWindow` 抓取「总览 / 智能答题 / MySQL 实操 / 题库 / 工具箱 / 设置 / 关于」七页截图逐页检查：无控件重叠、无文字拉伸、无按钮被遮挡。
- Rust `cargo build --release` 成功（29 条既有告警，含一条未使用变量提示）。
- Python 全量测试：**97 passed, 3 skipped**（本版只改 Rust 界面与版本文档）。

[1.5.1]: https://github.com/qiuxi903/TTLX-studio/releases/tag/v1.5.1

## [1.5.0] - 2026-12-30

### 新增

- **SQLite 单文件存储（`data\ttlx.db`）**：统一题库、旧试卷库、AI 缓存与运行索引全部迁入 SQLite；启用 WAL、显式事务和 `PRAGMA user_version` 结构版本，单条新增 / 修改 / 删除只写一行，不再整文件重写 JSON。
- **旧 JSON 自动迁移**：首次启动检测到旧的 `questions.json / bank.json / ai_cache.json` 时，先把它们原样复制到 `data\backup-json-pre-sqlite-<时间>\`，再在单个事务里导入并逐项校验数量；校验失败自动回滚。原 JSON 文件**不删除、不改写**，作为只读备份保留，由用户确认无误后手动删除。迁移只执行一次（`meta.legacy_json_migrated`），重复启动幂等。
- **AI 缓存合并去重**：带题干与选项的缓存记录合并进题库（按规范化 `stem_key + 正确选项` 匹配，只补空字段、不覆盖已有内容）；无法归属的历史缓存保留在 `ai_cache` 表兜底。`ai_cache.json` 不再写入。
- **题库页内编辑 / 删除 / 批量操作**：题库页新增服务端搜索（题干、选项、解析、来源、数据库名）、类型筛选、分页（每页 100 题）、每页全选 / 复选、单题「编辑」（题干、选项、答案字母、解析、口诀；MySQL 题可改标题与任务）、单题「删除」与「删除所选」，删除前有二次确认；修改即时落库。
- **CLI 题库管理**：`python -S -m ttlx_agent questions` 支持 `--search / --kind / --page / --page-size / --show ID / --edit ID JSON / --delete ID... / --delete-query 关键词 --yes / --export 文件 / --import 文件 [--replace]`。
- **备份与恢复**：新增 `storage`、`backup`、`backups`、`restore` 命令；首次迁移与每日首次启动自动备份到 `data\backups\ttlx-<时间>.db`（保留最近 10 份）；恢复前自动生成 `pre-restore` 安全快照。桥命令新增 `update_question`、`delete_questions`、`export_questions`、`import_questions`、`storage_info`、`backup_storage`、`list_backups`、`restore_storage`。
- **关于页存储信息**：显示 SQLite 引擎、schema 版本、数据库文件路径与大小、备份数量、JSON 迁移时间，并新增 v1.5.0 更新记录。

### 改进

- **查询与统计下推 SQL**：题库分页、类型筛选、关键词搜索（小写 `search_text` 列 + `LIKE`，2 字中文词也可命中）、`stats()` 统计全部由 SQLite 执行；编辑题干 / 解析后立即更新搜索列。
- **大批量导入**：`import_questions` 在单个事务里批量写入；2 万道合成题插入约 2.4 秒、搜索约 0.18 秒、单条更新 / 删除约 1 毫秒（实测，旧方案整文件重写会随题量线性变慢）。
- **数据保真**：迁移前后逐题逐字段比对 0 差异；题库记录原有字段与顺序、MySQL 的 `tasks / mysql_answer / guide_available` 等全部保留。

### 修复

- **静默丢题库风险**：旧实现 `QuestionStore.load()` 解析失败时静默清空列表，下一次保存就会覆盖原文件；现在改为事务写入，迁移前先备份并校验，损坏的旧 JSON 原样保留并报告错误，不会覆盖。
- **AI 缓存与题库双份数据不一致**：缓存不再是独立的事实来源，已合并进题库；剩余兼容表只存无法归属的旧记录。

### 验证

- Python 全量：**97 passed, 3 skipped**（新增 `tests/test_storage_sqlite.py` 8 项：迁移保真与幂等、损坏 JSON 不覆盖原文件、CRUD 与批量删除、搜索分页与通配符转义、AI 缓存合并 / 遗留缓存、备份恢复往返、2 万题性能）。跳过项同前：2 个需 32 位 PowerShell / `TTLX.Model.dll`，1 个需 6033 练习 MySQL。
- 测试实例数据副本演练：649 题（641 单选 + 8 MySQL，252 条 AI 学习）、386 条索引、6 份试卷、3 条冲突全部一致，逐字段 0 差异；数据库主文件约 1.8 MB；重复迁移返回已迁移；原 JSON 4 个文件保持原样。
- Rust `cargo build --release` 成功（28 条既有告警）；exe 4,874,240 字节，SHA-256 `82af3a4c3a7f96fd4f540d18ceac50431f02e729668de376871232f6f298c3fd`。

[1.5.0]: https://github.com/qiuxi903/TTLX-studio/releases/tag/v1.5.0

## [1.4.0] - 2026-12-30

### 新增

- **顶栏分别显示两个客户端的运行状态**：原来只有一个「客户端未运行 / 运行中」标签；现在拆成 **天天乐学** 与 **WLKS** 两个独立状态标签，各自显示运行中或未运行（含对应进程 PID），状态随 8 秒轮询和 MySQL 页刷新更新。Python `status` 新增 `clients` 字段（`ttlx_running/ttlx_pid/ttlx_name`、`wlks_running/wlks_pid/wlks_name`），兼容原有 `client` 字段。
- **MySQL 实操工作流工具栏**：在 MySQL 页顶部加入「截图模式」控制区：`▶ 一键智能答题`、解题模式（题库优先 + AI 补漏 / 仅本地题库 / 仅 AI 解题）、`解完自动写入数据库与答题文件` 复选项，以及 `刷新状态`、`仅扫描`、`仅解题`、`写入答案`、`回读校验`、`生成报告` 小按钮，并显示当前阶段、等待秒数和错误提示。
- **一键智能答题串联**：`一键智能答题` 自动执行 读取当前题目 → 按所选模式解题（题库命中时离线复用）→ 若勾选自动写入则写入数据库与答题文件 → 回读校验 → 生成报告；取消勾选时只解出方案并停在二次确认卡片，由用户决定是否写入。各步骤也可单独点击执行。
- **回读校验**：新增 `verify_ai_plan()` 与 `wlks_verify` 命令。只读检查，不会重新执行 SQL：核对答题文件夹、答案文件内容（无占位符）、`information_schema` 中方案涉及的 TABLE / VIEW / TRIGGER / PROCEDURE / FUNCTION / EVENT 是否真实存在，以及本次写入的 DML 步骤是否已成功执行；结果以逐项对勾/叉号卡片展示。
- **生成报告**：新增 `build_mysql_report()` 与 `wlks_report` 命令，把题目、解题模式、模型、耗时、方案步骤、写入结果与回读校验结果整理为 Markdown，写入 `runs/mysql-report-<题目>-<时间>.md`，界面可直接「打开报告」。
- **「关于」页面**：侧边栏「设置」下方新增「关于」页，展示版本横幅、运行环境（前端 / Agent 版本、Python、系统、数据目录、两个客户端状态、32 位回读组件）、版本更新记录（v1.4.0 至 v1.2.0）与构建信息（egui / eframe、内置 Python、comtypes、PyMySQL、MIT 许可证）。
- **MySQL 后端解题模式**：新增 `wlks_solve(question_id, mode)` 与 `wlks_solve` 命令，支持 `bank_first` / `bank_only` / `ai_only`；本地题库已有完整答案时 `bank_first` 与 `bank_only` 完全不调用 AI，仅 AI 解题成功后的方案仍会保存回题库供以后离线使用。

### 改进

- **MySQL 页面改为左题右答双栏**：左侧为当前题目，右侧为解答与执行结果，两栏各自独立滚动；窗口较窄时不再把所有内容堆成一列长文。
- **题目排版**：左侧保留题干、来源文件夹与「题目说明 / 数据库信息」浅色卡片，全部任务按题号拆成独立卡片（`题目 01`、`题目 02`…），任务文字加大字号与行距，不再是一整块纯文本。
- **解答排版**：右侧显示答案来源标签（题库保存 / 离线可套用、模型、耗时）、可执行步骤卡片（序号徽标、标题、SQL 代码块、答案文件内容）、原生 Markdown 解析、写入结果逐项清单、回读校验卡片与报告卡片。
- **移除无用内容**：删除 MySQL 页内置的 db_bus「参考解答」整块（原「一键应用参考解答」及 `wlks_guide` 的内置指南返回）和「自己练一练」SQL 练习台；`wlks_guide` 现在只提示使用题库保存的答案或仅解题 / 一键智能答题。题库统计 `mysql_answered` 只计算真正保存了完整 `mysql_answer` 的实操题，不再把内置指南算作已解答；题库页移除「含参考解答」标签。
- **题库页同步**：移除基于内置指南的已保存答案计数，只显示真实保存的 MySQL 答案。

### 修复

- **MySQL 写入后无法确认结果**：写入完成不再只显示一条消息，而是紧接自动回读校验与报告（一键流程），手动写入后也会展示逐项写入结果并更新校验 / 报告入口。
- **客户端状态混淆**：天天乐学与 WLKS 同时运行时不再互相覆盖运行状态；任一未运行时也能准确区分是哪一个。

### 验证

- Python 测试（Python 3.14）：**89 passed, 3 skipped**；跳过项为 2 个需要 32 位 PowerShell / `TTLX.Model.dll` 的既有落盘回读测试，以及 1 个需要 6033 练习 MySQL 的集成测试。新增覆盖：`wlks_solve` 三种模式在题库命中时不调用 AI、`wlks_guide` 不再返回内置指南、`wlks_verify` / `wlks_report` 回读答案文件与数据库对象并生成报告。
- Rust 前端：`cargo build --release` 成功（27 条既有 f32 字面量告警）；`bin\ttlx-studio.exe` 4,787,200 字节，SHA-256 `4fffeafbd3aed477353e5af07db469a7375ac4eeeb0c8bf6aa4766a7c5dbcd19`。
- 便携包与测试实例同步结果见 `对话记录.md` 与根目录 `README.md`。

[1.4.0]: https://github.com/qiuxi903/TTLX-studio/releases/tag/v1.4.0

## [1.3.1] - 2026-12-29

### 修复

- **MySQL 计数题被 TTLX 关键词判分扣分**：真实成绩为 97.3/100，db_education 全满分；唯一失分是 db_bus 第 6 题 `cx3.txt`。题库缓存的答案用了语义等价的 `COUNT(a.aid)`，但 TTLX/WLKS 自动判分明确要求字面关键词 `COUNT(*)`，因此第 27 项关键词与第 29 项执行校验失败，扣 2.7 分。AI 提示词新增判分兼容规则：统计行数/次数/数量必须写 `COUNT(*)`，不要用 `COUNT(字段)` 或 `COUNT(1)`；同时保留题面/模板已有函数、表名、列名、别名。
- **题库中已保存的错误 db_bus 答案已修复**：测试实例 `wlks-mysql-ce93c85209dd` 的 `mysql_answer.steps`（cx3.txt）及 Markdown 改为语义正确且含 `COUNT(*)` 的写法：按司机用 `LEFT JOIN (SELECT did, COUNT(*) AS cnt FROM t_attendance GROUP BY did)`，外层 `COALESCE(a.cnt, 0)`；无发车记录的司机仍显示 0，不再用语义正确但判分不认的 `COUNT(a.aid)`。修改前备份为 `data\questions.json.bak-20261229-2116-db_bus-wrong-answer`。

### 验证

- 读取 K_CLIENT 成绩页只读结果：总得分 97.3/100；MySQL 第1题 db_education 50/50，第2题 db_bus 47.3/50；db_bus 51 个检查只错第 27、29 项，均指向 cx3.txt 的 `COUNT(*)` 关键词。
- Python 测试新增断言 AI 提示词含 COUNT(*) 规则；全量通过（见对话记录）。

[1.3.1]: https://github.com/qiuxi903/TTLX-studio/releases/tag/v1.3.1

## [1.3.0] - 2026-12-29

### 新增

- **MySQL AI 解答持久化到题库**：AI 解析成功生成合法可执行步骤后，立即把完整 `markdown`、`steps`（含 SQL、答案文件 content）、模型、耗时、token 上限、生成时间写入该实操题记录的 `mysql_answer`（保存在本机 `data\questions.json`）。重新读取同一道题（即使答题文件夹 GUID 改变、合并回原题 id）不会丢失已保存答案；以后没有 AI / 不联网也能直接复用。
- **离线应用题库答案**：读取当前 MySQL 题时自动载入已保存解答，标题显示「题库保存的 MySQL 解答 / 题库缓存 · 离线可套用」，按钮变为「应用题库答案」，二次确认后执行原保存的 SQL 与文件步骤。即使程序重启、内存中的方案为空，`wlks_ai_apply` 也会从题目记录的 `mysql_answer.steps` 回退加载，不调用 AI。仍保留「重新 AI 解析（需联网）」可手动刷新。
- **题库页显示 MySQL 答案**：题库 MySQL 详情显示「已保存解答 · 离线可套用」、步数、保存时间/模型和渲染后的完整解答；左侧列表标注「已存答案」，含解析统计/筛选只计算真正有内置或已保存答案的 MySQL 题。点击「打开 MySQL 实操」会直接载入该题并带出缓存答案。
- **防覆盖保护**：被截断、解析失败、缺少可执行步骤的 AI 结果不写入、不覆盖此前保存的好答案；保存失败只给出警告，仍显示本次新生成的答案。

### 验证

- 新增测试：成功 AI 解析保存完整 markdown/steps/model/耗时/时间；模拟重启后无 API Key 的新 Agent、同题 GUID 改变重新收集仍保留原 id 与保存答案；清空内存方案后 `wlks_ai_apply(confirm=True)` 从题库回退执行且完全未调用 AI；无效/截断结果不会覆盖已保存答案；`mysql_answered` 统计正确。
- Python 全量：**88 passed, 1 skipped**。Rust 构建及 v1.3.0 便携包验证见 `对话记录.md`。

[1.3.0]: https://github.com/qiuxi903/TTLX-studio/releases/tag/v1.3.0

## [1.2.2] - 2026-12-29

### 修复

- **状态 / 默认 SQL 动作拿旧题数据库报错**：题库中仍有更早的 WLKS `chinese_music_library` 记录排在前面，而当前 TTLX `db_ticket` 的合并记录还在原索引；`wlks_status` 取第一个 MySQL 题作为状态目标，于是连接 TTLX 已启动的 3306 后误报「数据库 chinese_music_library 不存在」。`Agent._practical_record()` 在未给 id 时改为按 `collected_at` 选择最新实操题；`QuestionStore.upsert()` 合并重新收集的实操题时把它移动到列表首位。显式传入 id 的 guide / AI / SQL 仍按该题执行。
- **TTLX 判分标准答案的 TIMESTAMP 习惯**：根据真实「答案详情」核对，审计表学生答案与标准答案唯一差异是 `insert_time` 的 `Extra`：学生为空，标准为 `on update CURRENT_TIMESTAMP`（题面只写了 TIMESTAMP、不能为空）。AI 提示词新增提醒：此类题面的插入/记录 TIMESTAMP 列，为符合该考试平台判分习惯，显式写 `DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP`，并在解析中注明这是平台判分习惯，实际插入时间语义只需 DEFAULT CURRENT_TIMESTAMP；题面明确写了别的行为时以题面为准。

### 验证

- 新增回归：重复收集后实操题移到列表首位；未给 id 的 `_practical_record()` 即使旧 WLKS 题排在前面也选择 `collected_at` 最新的 TTLX db_ticket；AI 提示词包含 TIMESTAMP 判分兼容说明。
- 现场实查（只读）：TTLX 运行的 MySQL 5.7.43 监听 3306，`SHOW DATABASES` 只有 information_schema / db_ticket / mysql / performance_schema；没有 chinese_music_library，确认是选错题而不是库被重置。
- 在 TTLX「答案详情」读取：9 个得分点有 8 个满分，仅 `order_insert_audit` 得 1.766667/3；学生与标准除 `insert_time` Extra 外一致，标准要求 `on update CURRENT_TIMESTAMP`。其余任务满分，总分 38.766667/40。
- Python / Rust 构建与便携包验证见 `对话记录.md`；版本升到 `1.2.2`。

[1.2.2]: https://github.com/qiuxi903/TTLX-studio/releases/tag/v1.2.2

## [1.2.1] - 2026-12-29

### 修复

- **「读取当前题目」后仍提示还没有收集到 MySQL 实操题**：同一道实操题在重新读取时可能因答题文件夹 GUID 变化得到新的文本哈希，但题库会按「数据库 + 任务文本」合并到原记录 id。`read_and_collect` 之前返回了新哈希对象而不是实际存储的合并结果，导致 UI 随后拿错误 id 调参考解答 / AI 解析。现在始终返回真正入库的记录；`_practical_record` 对旧 UI 传来的已失效 id 回退到最近一道 MySQL 实操题，不再误报未收集。

### 改进

- **题干结构化展示**：解析时新增 `intro`（题目说明 / 数据库信息 / 其他非任务内容，去掉分隔线并整理空行），`tasks` 逐题独立展示。MySQL 页把原来的整块长文本改成「其他内容 · 题目说明 / 数据库信息」+「全部任务（逐题分开）」，每个题号一个独立小卡片，默认展开；旧记录没有 `intro` 时前端自动从原文回退拆分。
- **参考解答排版**：AI 解析结果改为原生浅色排版，不再原样显示 `#`、`**`、反引号和代码围栏。支持多级标题、粗体、行内代码、有序 / 无序列表、引用、分隔线、表格和带底色的 SQL 代码块，显示高度从 260 提升至 420；提示词也要求 `## 第 N 题 · 简短标题` 分节和 ```sql 代码块。
- **读取速度**：TTLX 增加 Win32 `WM_GETTEXT` 原生快速路径，按活动面板顺序直接取 `txtQuestion` + `txtTitle`，验证成功就不再遍历包含大量旧题元素的整棵 UIA 树；原有 UIA 路径保留为回退。真实 TTLX 页面读取（含收集）实测约 **0.344s → 0.017s**。
- **AI 等待反馈与输出提速**：生成期间按钮显示已等待秒数、转圈和阶段提示，完成后显示上次耗时（由既有 `latency_ms` 提供）。提示词要求按题号简洁分段、不重复题干、不写寒暄或备选方案，保留必要 SQL 与全部题号，减少输出 token 等待；原有长超时 / 大输出上限保留。

### 验证

- Python 全量（Python 3.14）：**85 passed, 1 skipped**。新增测试覆盖重复读取返回合并 id、旧 id 回退、`intro` 拆分、原生快速路径不调用 UIA。
- 用真实 TTLX 当前题目的临时题库副本跑 `Agent.wlks_read_question → wlks_guide`：返回已有 id `wlks-mysql-5070d4aedce7`，记录的 `intro` 684 字符、stem 2228 字符，guide 不再报未收集；读取+收集约 0.017s。验证主体只写临时副本；诊断时一次重复 upsert 仅刷新了真实题库中同一题的 `collected_at`（未改题文/答案/结构）。
- Rust `cargo build --release --locked` 成功；全量测试后生成新版便携包并做隔离启动验证，见对话记录。

[1.2.1]: https://github.com/qiuxi903/TTLX-studio/releases/tag/v1.2.1

## [1.2.0] - 2026-12-29

### 新增

- **无需安装 Python 的 Windows x64 便携发行包**：在程序根目录内置官方 CPython 3.12.10 `embed-amd64`（`python\python.exe`、标准库、DLL 与许可证）。启动器优先使用包内解释器，不再依赖系统 Python / PATH / pip / 测试目录；在不含任何系统 Python 的干净设备上解压整个 ZIP 即可运行。
- **嵌入式 Python 路径配置**：打包时自动修改 `python312._pth`，加入 `..` 让包内解释器找到同级 `ttlx_agent` 与已 vendored 的 `comtypes` / `PyMySQL`；启动器继续兼容 `TTLX_PYTHON`、系统 Python 与 `py -3` 回退。
- **可复现打包脚本 `scripts/build_portable.py`**：校验官方运行时 SHA-256、安全解压、配置 `.pth`、用仅含内置运行时的环境做导入探测；仅复制程序/文档/测试源码和空白 `data\README.md`，拒绝打包 `data\*.json` / `runs\`，生成 `PORTABLE-MANIFEST.json`（逐文件 SHA-256）。
- **包内说明**：`README-PORTABLE.txt`、`docs/portable.md`、`docs/release-notes-v1.2.0.md`，写明必须整包解压、空白题库的正常首次状态、迁移数据时不要泄露明文 API Key。
- **启动诊断**：无法启动 Agent 时提示确认 `python\python.exe`、`ttlx_agent\`、`bin\ttlx-studio.exe` 均完整；避免只有系统 Python 缺失时只给出模糊错误。
- 保留 v1.1.0 TTLX MySQL 读题适配和 v1.1.1 数据库双写 / 触发器 / 存储过程强制回读校验。

### 验证

- 在清空 Python 的 PATH / PYTHONPATH 的隔离解压目录：包内 `python\python.exe -S -m ttlx_agent status` 输出 Python 3.12.10 / Agent v1.2.0，空数据目录首次运行自动建立空题库。
- 从隔离解压目录启动 `bin\ttlx-studio.exe`，子进程实际使用包内 `python\python.exe`，`data\bridge.log` 记录 `version=1.2.0`；窗口正常启动、关闭。
- Python 全量回归测试（Python 3.14，2026-12-29）：**80 passed, 3 skipped**；Rust `cargo build --release --locked` 成功。详见发布说明与对话记录。

[1.2.0]: https://github.com/qiuxi903/TTLX-studio/releases/tag/v1.2.0

## [1.1.1] - 2026-12-29

### 修复

- **MySQL 一键写入不再可能只写本地 txt**：若 AI 给补全后的 `触发器.txt` / `存储过程.txt` 等答案文件的内容是可执行的数据库 DDL/DML（如 `CREATE TRIGGER`、`CREATE PROCEDURE`），即使 `steps.sql` 为空，程序也会自动把这份完整文件合并进实际执行的 SQL，并把模板定义作为数据库对象定义；仅纯 SELECT 的查询文件允许 `sql=[]`。只有文件、没有数据库 SQL 的非查询内容会被拒绝。
- **数据库写入更严格**：`apply_ai_plan` 仍会在确认后执行 SQL、写答案文件；SQL 来自文件的步骤会标记 `sql_from_file`。执行成功后不再只凭“cur.execute 没报错”，而是查询 `information_schema` 校验新建的 TABLE / VIEW / TRIGGER / PROCEDURE / FUNCTION / EVENT 确实存在于数据库，核对失败时 `ok=false`。结果/校验记录新增实际执行条数、影响行数及 `db_objects`。
- **AI 方案完整性**：必须覆盖题目的每一个编号；缺题或只返回不完整步骤时不再给出可一键写入的方案。拒绝仍含 `【】` 空位的 SQL / 模板，避免把未完成的 txt 或 SQL 写入。
- **给 AI 看原始答案模板**：请求 AI 解析前读取试题文件夹顶层的 `.txt` / `.sql` 答案文件（排除 `.bak-*`、大文件和 MySQL 数据目录）放入提示词，要求只替换 `【】` 空位、保留标记外全部原始代码；明确要求改数据库的题目必须同时返回数据库 SQL，触发器和存储过程必须是 `file+content` **以及**完整可执行的 `CREATE ...`。

### 验证

- 对当前题目的 MySQL 数据目录做隔离副本查询：`db_ticket` 中已存在 `order_insert_audit` 表、`v_ticket` 视图、`trg_ticket_order_insert` 触发器、`proc_count_pay_status` 存储过程，数据行、视图与触发/过程定义均已写入；未在隔离副本启动过原始服务端口。
- 在隔离副本调用触发器：手机号 5 位写入 `手机号格式异常`，11 位写入默认 `正常`；调用存储过程 `已支付` 返回 11 条 / 1994.00，与直接 SELECT 聚合一致。测试事务已 rollback。
- 新增真实 MySQL 5.7 集成验证：仅以文件给出的触发器/存储过程经新逻辑自动执行后，在隔离临时数据库创建对象、UPDATE 行、INSERT 触发审计、CALL 过程输出均通过；对象校验返回 table/trigger/procedure 均存在。
- Python 单元测试新增文件转数据库 SQL、分叉 SQL 以模板覆盖、占位符/非 SQL 文件拒绝、模板读取、对象存在校验、缺失题号拒绝及提示词模板校验；全量：**82 passed, 1 skipped**（Python 3.12.3，2026-12-29）。

[1.1.1]: https://github.com/qiuxi903/TTLX-studio/releases/tag/v1.1.1

## [1.1.0] - 2026-12-29

### 新增

- **MySQL 实操适配 TTLX 学生端**：在原有 WLKS（`K_CLIENT.EXE`）之外，支持从 TTLX（`TTStuentExam`）的 MySQL 做题页读取当前题目。通过 UI Automation 读取 `txtTitle` 的答题说明与试题文件夹、`txtQuestion` 的题干；不点击“答题”、不发送键鼠输入、不修改客户端。
- **TTLX MySQL 页面识别与解析**：识别 TTLX 题目中的 `当前试题文件夹为“...”`、`MySQL连接地址为...`、端口与密码说明，正确拆分最多 30 项任务，并把来源记录为 `TTLX · 学生端`。TTLX 在其它页面（例如选择题页）时不会误当成 MySQL 题目，会继续尝试 WLKS。
- **TTLX 多题页面后仍能读取当前题**：TTLX 翻题后会把旧题面板留在同一窗口的 UIA 树里；读取按真实树顺序取第一个“当前活动面板”并配对相邻的 `txtTitle` / `txtQuestion`，不会按文本长度误取较长的历史题或串用别的说明。
- **双客户端状态显示**：MySQL 实操页分别显示 TTLX / K_CLIENT 是否运行；读取失败时给出针对当前客户端的提示。既有的题目收集、AI 解析、确认后一键写入与 SQL 练习台继续沿用。

### 验证

- 新增 TTLX 解析、UIA 双控件读取、TTLX 优先与 WLKS 回退、题目收集来源测试。
- 使用当前 TTLX 的真实 MySQL 做题页做只读探测：在多道旧题面板仍留在窗口内时，仍正确选中当前活动 MySQL 题；`txtTitle + txtQuestion` 读取成功，数据库、9 项任务与当前试题文件夹解析成功。未点击客户端、未写入答题文件或数据库。

[1.1.0]: https://github.com/qiuxi903/TTLX-studio/releases/tag/v1.1.0

## [1.0.3] - 2026-12-28

### 新增

- **MySQL「AI 解析」支持一键写入**：AI 返回完整 Markdown 解析的同时给出结构化 `steps`（SQL + 答案文件）。解析成功后界面出现「一键写入 AI 方案」按钮，二次确认后执行 SQL、写入答案文件，并显示执行结果与文件回读详情。
- **AI 方案写入安全**：未确认不会执行；只写当前题目的答题文件夹内的单个文件名（禁止路径）；原文件先备份为 `.bak-时间戳`；SQL 在练习 MySQL 中以当前数据库执行；失败时精确停止并报告步骤。
- **AI 解析提示改进**：解析中若输出被截断或不是合法 JSON 方案，仍显示文字解析并提示无法提取可执行步骤。
- **新版客户端落盘目录识别**：自动识别 `C:\\TTLX\\TTLXExam\\<guid>\\<paper>` 与 `C:\\TTLX\\TTLXExercise\\<guid>\\<date>\\<paper>` 嵌套结构（如 `4948-7270`、`QQ1400-5487`），兼容旧版 `C:\\ProgramData\\TTLXData\\Exercise`；找不到落盘目录时仍继续点击填入（仅标记无法回读校验）。

### 验证

- WLKS 定向测试 8 passed, 1 skipped；全量 Python 测试 70 passed, 3 skipped, 1 项既有 `test_real_native_suspend_and_resume_on_dummy_process` 失败（与本版无关）。
- 真实网关结构化解析探测：返回 4739 字符合法 JSON，包含 2583 字符 Markdown 与 9 个可执行步骤（7 条 SQL、2 个答案文件 tj11.txt / tj12.txt）。
- 新增测试覆盖结构化方案解析、`apply_ai_plan`（确认、SQL 顺序、文件写入、备份、回读校验）及 Agent 缓存方案与确认执行。
- Rust `cargo build --release --locked` 成功。

[1.0.3]: https://github.com/qiuxi903/TTLX-studio/releases/tag/v1.0.3

## [1.0.2] - 2026-12-27

### 修复

- **MySQL AI 解析不再因推理模型思考占满输出额度而失败**：长文解析的初始 `max_tokens` 从 3000 提高到 16384，通用重试上限从 4096 提高到 32768；推理模型把额度花在思考上时，会自动提高额度重试。
- **截断的部分输出不再冒充完整解析**：`finish_reason=length` 即使已有部分正文也会加倍额度重试；重试耗尽仍被截断时，在解析末尾明确提示「可能不完整」。
- **MySQL 解析的超时放宽**：仅对长文解析把超时下限提高到 240 秒（原默认 60 秒），避免深度思考模型生成较长解析时提前超时。
- **不再重复显示同一错误**：Rust 端对 WLKS 读取 / AI 解析错误不再同时写「操作失败」和专用错误两行日志。
- 没有内置参考解答的题目（如 `db_hrm`）提示更明确：这不是错误，可使用上方 AI 解析或 SQL 练习台。

### 验证

- 新增 4 个回归测试（空内容思考截断、已有部分正文的截断重试、重试耗尽截断标记、`wlks_ai_analyze` 的大额度 / 长超时），共 69 passed；另有 1 项既有进程挂起测试在当前环境失败（与本次修改无关）。
- 真实网关验证（`yuyun-x0.28-deepseek`）：支持 16384/32768 `max_tokens`。
- 真实 MySQL AI 解析回归：`db_hrm` 9 项任务，耗时约 61 秒，返回 7120 字符 Markdown，`truncated=false`、`max_tokens=16384`，9 项任务全部出现。

[1.0.2]: https://github.com/qiuxi903/TTLX-studio/releases/tag/v1.0.2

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
