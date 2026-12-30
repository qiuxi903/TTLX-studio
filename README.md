# TTLX Studio

TTLX Studio 是一个面向 Windows 的练习辅助桌面工具：**Rust（egui / eframe）负责原生界面，Python 负责题库、AI 解题与客户端自动化**。它把「扫描题目 → 本地题库 / AI 补漏 → 写入练习客户端 → 落盘回读校验 → 生成练习报告」串成一条可复现的流程，并提供 MySQL 实操、题库管理、配置编解码等工具。

> **仅用于练习 / 模拟模式与错题复盘。** 请遵守所在学校、考场和平台规则，不要将本工具用于真实计分考试或任何违约、违法场景。本项目与考试客户端、学校及考试机构没有关联。

## 当前版本

- **v1.7.2** · 「AI 调用 · 站点与模型」改为分块卡片：左侧站点列表，右侧「站点设置 / API Key / 模型」三块独立卡片；超宽窗口设置字段同行，管理页隐藏调用统计卡，1920 下基本一屏放完
- 发行说明：[docs/release-notes-v1.7.2.md](docs/release-notes-v1.7.2.md)
- 下载与校验：[GitHub Releases](https://github.com/qiuxi903/TTLX-studio/releases)

### 从空白数据开始

仓库和发行包**不包含任何题库、AI 缓存、运行历史、截图或 API Key**。首次启动时会自动创建空题库和空白设置：

- 不配置 AI Key 也可以启动、查看界面和使用本机工具；但空题库不会凭空给出答案。
- 配置任意 OpenAI 兼容接口后，AI 解出的单选题会自动保存到本地题库，之后即使不联网或使用「仅本地题库」也能复用。
- 如果你还保留旧版 PowerShell 助手的历史练习目录，可以显式设置 `TTLX_LEGACY_DIR` 后用可选的 `bank --rebuild` 导入；没有设置时不会自动扫描相邻目录，也不会导入任何旧题。

## 功能

| 模块 | 说明 |
| --- | --- |
| 原生桌面端 | Rust `egui / eframe` 亮色 UI，八个页面：总览、智能答题、MySQL 实操、题库、工具箱、**AI 调用**、设置、关于；顶栏分别显示天天乐学与 WLKS 的运行状态 |
| 工作区布局（v1.7.0） | 智能答题 / AI 调用 / MySQL 实操统一为「紧凑工具栏 + 自适应双栏」：主操作固定在右上角，模式用分段控件，分步操作单独一行；智能答题含「题目详情 / 运行日志」页签，AI 调用含「实时调用 / 站点与模型 / 调用历史」子页，MySQL 的写入确认、写入结果、回读校验与报告固定在解答栏顶部 |
| 统一题库 | 按题目（而非试卷）组织；单选题按题干 + 正确选项合并来源，保留同一题干的不同选项变体；同时支持 MySQL 实操题。题库页支持搜索、分页、编辑、单题删除与全选批量删除 |
| 本地存储 | **SQLite 单文件 `data\ttlx.db`**（WAL + 事务 + 结构版本 v2，含 `ai_calls` 调用记录）；旧 JSON 自动备份到 `data\backup-json-pre-sqlite-<时间>\` 后迁移并保留为只读备份；每日自动备份到 `data\backups\`，支持 `backup / backups / restore` 命令；`config.json` 与 `runs\` 报告仍为独立文件 |
| AI 解题 | OpenAI 兼容接口（DeepSeek、OpenAI、Ollama、vLLM 等）；结构化答案、解析、速记；缓存、重试与致命错误熔断 |
| AI 调用与站点管理 | 独立「AI 调用」页（不做聊天）：流式思考日志、首 token / 总耗时、输入 / 输出 / 思考 / 合计 token、按模型单价可选估算费用；多站点 + 每站点多 Key / 多模型、一键获取模型列表；每次调用（自动答题 / MySQL 解析 / 连接测试）保存到 SQLite `ai_calls`，可筛选、看详情与清空 |
| 自动入库 | 每道 AI 成功解出的新选择题立即写入 SQLite 题库（`data\ttlx.db`）；重启、重建题库后仍可离线复用；选项乱序时按正确选项文本重新映射字母 |
| 客户端自动化 | Win32 原生快速读取题干与选项；UIA 作为后备；扫描只点击一次题号 1，其余用 F2 翻题；作答每题只点击一次选项 |
| 落盘校验 | 调用客户端自带的 `TTLX.Model.dll` 解码 gzip + BinaryFormatter 答案文件；支持历史映射与「待确认」状态，不伪报成功 |
| 安全阀 | 有未解题时一键流程停在作答前；归位失败中止；Edge 保护期间拒绝操作被暂停的客户端 |
| Edge 练习保护 | 暂停 `TTStuentExam` 练习进程，防止它关闭 Edge；关闭 Edge 或手动结束后恢复进程 |
| TTLX 配置编解码 | 纯 Python 处理 Base64 → gzip → .NET `BinaryFormatter(List<string>)`；自动备份、回读校验，未修改时字节级一致 |
| MySQL 实操 · WLKS / TTLX | 只读读取 WLKS（`K_CLIENT.EXE`）或 TTLX 学生端（`TTStuentExam`）的 MySQL 做题页；解析试题文件夹 / 数据库 / 端口 / 任务。页面为**左题右答双栏**：左侧按题号分区展示题目说明与任务，右侧展示解答来源、可执行步骤、SQL / 答案文件与写入结果。顶部工作流支持**一键智能答题**（读取 → 按模式解题 → 可选自动写入 → 回读校验 → 生成报告），以及仅扫描 / 仅解题 / 写入答案 / 回读校验 / 生成报告独立操作。**AI 成功解析的 MySQL 答案（Markdown + 可执行步骤）自动保存到题库 `mysql_answer`，下次相同题目可直接「应用题库答案」离线套用，无需联网或重新调用 AI**；写入同时执行 SQL 与答案文件，补全的触发器 / 存储过程文件自动进库，并按 `information_schema` 回读校验，校验结果可写成 Markdown 报告 |

## 下载与运行

从 [Releases](https://github.com/qiuxi903/TTLX-studio/releases) 下载 Windows 版本压缩包，解压后保留整个文件夹并运行 `bin\ttlx-studio.exe`。

> **v1.2.0 起的便携包**在程序根目录内置 `python\python.exe`（官方 Python 3.12.10 embed-amd64）和 `ttlx_agent\`，因此干净的 Windows x64 电脑不需要另装 Python、pip 或任何测试环境。必须解压**整个** ZIP，不能只拿 exe；详细说明见 [docs/portable.md](docs/portable.md)。

**运行环境**

| 项目 | 要求 |
| --- | --- |
| 系统 | Windows 10 / 11（64 位） |
| Python | **便携发行包已内置 Python 3.12.10，无需安装，也不依赖系统 PATH**；仅从源码运行或使用普通源码包时才需要自备 Python 3.10+ |
| Python 依赖 | **无需安装**。`comtypes 1.5.1` 与 `PyMySQL 1.2.4` 已随项目内置在 `ttlx_agent\_vendor\`，并保留各自许可证 |
| 练习客户端 | 可选。自动读取 / 作答需要已安装并登录对应练习客户端，进入一份可重答的单选题练习卷 |
| 落盘回读 | 可选。需要系统 32 位 Windows PowerShell 与客户端自带的 `TTLX.Model.dll` |
| MySQL 实操 | 可选。写入答案与回读校验需要本地练习 MySQL 服务；读取题目需要 WLKS 或已进入 MySQL 做题页的 TTLX 学生端 |

启动后 Rust 前端会自动拉起 Python Agent（JSON Lines 双向通信）。命令行自检：

```powershell
python -S -m ttlx_agent status    # -S 禁用 site-packages，验证不依赖外部 pip 包
```

便携包内在没有系统 Python 的机器上可直接用自带解释器自检：

```powershell
.\python\python.exe -S -m ttlx_agent status
```

## 首次使用

1. 打开练习客户端并登录，进入一份**可重答的单选练习卷**。
2. 启动 TTLX Studio，在「总览」确认 Python Agent 在线、客户端已识别。
3. 进入「AI 调用」，在「AI 站点 / Key / 模型管理」新建或编辑站点，填写接口地址，添加 API Key，点击「获取模型列表」或手动添加模型并设为默认；可点「测试连接」验证。Key 只保存在本机 `data/config.json`，界面只显示掩码，不会写入日志或报告。之后在「智能答题」或 MySQL 解析中的每次 AI 调用，都能在「AI 调用」看到实时思考日志、耗时、token 与历史记录。
4. 进入「智能答题」，选择题库优先 / 仅本地 / 仅 AI 模式和题量，点击「一键智能答题」。
5. 在运行结果中查看逐题解析与落盘校验；报告位于 `runs\<运行编号>\report.md`。

默认流程：

- **题库优先 + AI 补漏**：先查历史题库与 AI 已收录题，未命中再调用 AI。
- **仅本地题库**：完全离线；题库为空时不会作答，也不会点击客户端。
- **仅 AI 解题**：跳过本地题库，全部交给模型；成功答案仍会自动收录。

> 首次使用没有题库是正常状态：用 AI 解出的新题会自动积累，之后即可离线复用。

## 数据与隐私

运行时数据都在项目的 `data/` 与 `runs/` 目录，已由 `.gitignore` 排除：

| 路径 | 内容 | 是否入库 |
| --- | --- | --- |
| `data/ttlx.db` | **SQLite 主存储**：统一题库（历史题 + AI 新收录 + 实操题）、旧试卷索引、遗留 AI 缓存、运行索引、**AI 调用记录与思考日志（`ai_calls`，最近 1000 条）** | 否 |
| `data/ttlx.db-wal` / `-shm` | SQLite WAL 日志与共享内存（正常运行时存在，关闭后自动合并） | 否 |
| `data/backups/` | 自动 / 手动数据库备份 `ttlx-<时间>.db`（保留最近 10 份） | 否 |
| `data/backup-json-pre-sqlite-<时间>/` | 首次迁移前的旧 JSON 原样备份 | 否 |
| `data/config.json` | 本机设置，包含 API Key（明文 JSON） | 否 |
| `data/questions.json` / `bank.json` / `ai_cache.json` | **仅迁移前存在**；v1.5.0 起不再写入，保留为只读备份，可手动删除 | 否 |
| `data/bridge.log` | Rust ↔ Python 桥日志 | 否 |
| `runs/<run_id>/` | 每次运行的扫描、答案、校验与报告 | 否 |

`data/README.md` 说明了自动创建的文件。**不要提交 `data/` 或 `runs/` 中的任何内容，也不要公开分享 `data/config.json`。**

常用环境变量：

| 变量 | 作用 |
| --- | --- |
| `TTLX_HOME` | 覆盖项目根目录（测试 / 便携场景） |
| `TTLX_DATA_DIR` | 覆盖 `data/` 位置 |
| `TTLX_LEGACY_DIR` | 旧版 PowerShell 助手目录；只有显式设置后才启用旧题库导入 |
| `TTLX_AI_API_KEY` / `DEEPSEEK_API_KEY` | 覆盖或提供 AI Key |
| `TTLX_AI_BASE_URL` / `TTLX_AI_MODEL` | 覆盖接口地址 / 模型 |

启用 AI 时，题干与选项会发送给你配置的 AI 服务；请自行确认该服务的隐私条款。

## 可选：导入旧版题库

TTLX Studio 可以读取旧版 PowerShell 助手生成的历史练习产物（`ttlx-choice-helper\answers\`、`archive\` 等）。这部分**不随本项目分发**，仅用于迁移自己的数据，且必须通过环境变量显式启用；启动和重建题库时都不会自动读取相邻的 `ttlx-choice-helper` 目录：

```powershell
$env:TTLX_LEGACY_DIR = "D:\path\to\ttlx-choice-helper"
python -S -m ttlx_agent bank --rebuild
```

没有旧目录时 `bank --rebuild` 会得到空题库。平时启动不需要该目录。

## 命令行

Python Agent 提供完整 CLI，可无 GUI 使用：

```powershell
python -S -m ttlx_agent status
python -S -m ttlx_agent questions
python -S -m ttlx_agent runs
python -S -m ttlx_agent config --base-url https://api.deepseek.com/v1 --model deepseek-chat --api-key sk-...
python -S -m ttlx_agent test-ai
python -S -m ttlx_agent scan --total 70
python -S -m ttlx_agent solve --mode bank_first
python -S -m ttlx_agent answer
python -S -m ttlx_agent verify
python -S -m ttlx_agent report
python -S -m ttlx_agent run --no-answer
```

工具箱与 MySQL：

```powershell
python -S -m ttlx_agent edge-guard
python -S -m ttlx_agent codec-open "C:\path\to\NET\3\Edge"
python -S -m ttlx_agent codec-encode "C:\path\to\NET\3\Edge.edit.txt"
python -S -m ttlx_agent wlks-status
python -S -m ttlx_agent wlks-read
python -S -m ttlx_agent wlks-apply --confirm   # 应用已保存的 MySQL 方案：会写数据库与答题文件，需显式确认
```

题库管理与存储：

```powershell
python -S -m ttlx_agent questions --search 索引 --page 1
python -S -m ttlx_agent questions --edit <题目ID> '{"answer":"B","explanation":"新的解析"}'
python -S -m ttlx_agent questions --delete <题目ID> [更多ID...]
python -S -m ttlx_agent questions --delete-query "关键词" --kind choice --yes
python -S -m ttlx_agent questions --export backup-questions.json
python -S -m ttlx_agent questions --import backup-questions.json [--replace]
python -S -m ttlx_agent storage      # 存储引擎、schema 版本、数据库路径与迁移信息
python -S -m ttlx_agent backup       # 立即备份到 data/backups/
python -S -m ttlx_agent backups      # 列出备份
python -S -m ttlx_agent restore <备份文件>
```

MySQL 的解题模式、回读校验与报告生成在桌面端「MySQL 实操」页使用，对应桥命令 `wlks_solve`、`wlks_verify`、`wlks_report`；旧的内置指南 / SQL 练习命令仍保留在 CLI 中但不再提供内置九步答案，界面已移除这两个区块。

## 架构

```text
┌──────────────────────────────┐         JSON Lines          ┌──────────────────────────────────────┐
│  Rust 前端 (bin/ttlx-studio) │  stdin:  {"id","cmd","params"} │  Python Agent (ttlx_agent)           │
│  egui / eframe 0.29          │ ◄──────────────────────────► │                                      │
│  · 七个页面 / 实时事件       │  stdout: {"type":"event"...}  │  agent.py      工作流状态机           │
│                              │                              │  storage.py    SQLite / 迁移 / 备份  │
│  · 侧车进程管理 / 自动重连   │          {"type":"response"} │  bridge.py     JSONL 协议             │
└──────────────────────────────┘                              │  bank.py       试卷式题库 / 模糊匹配   │
                                                              │  questions.py  按题目题库 / AI 自动入库│
                                                              │  ai.py         OpenAI 兼容客户端 / 缓存│
                                                              │  automation.py UIA + Win32 自动化     │
                                                              │  saved_answers.py  32 位落盘回读       │
                                                              │  verifier.py / report.py  校验与报告   │
                                                              │  edge_guard.py / winproc.py 进程保护   │
                                                              │  codec.py      TTLX 配置 NRBF 编解码   │
                                                              │  wlks.py / wlks_guide.py  MySQL 实操   │
                                                              └──────────────────────────────────────┘
```

```text
ttlx-studio/
├─ bin/ttlx-studio.exe          发行包中的已编译 Rust 前端
├─ data/                       运行时数据（空白；除 README 外被忽略）
├─ runs/                       运行产物（自动创建并被忽略）
├─ docs/release-notes-v1.7.2.md
├─ docs/release-notes-v1.7.1.md
├─ docs/release-notes-v1.7.0.md
├─ docs/release-notes-v1.6.0.md
├─ docs/release-notes-v1.5.2.md
├─ docs/release-notes-v1.5.1.md
├─ docs/release-notes-v1.5.0.md
├─ docs/release-notes-v1.4.0.md
├─ docs/release-notes-v1.3.1.md
├─ docs/release-notes-v1.3.0.md
├─ docs/release-notes-v1.2.2.md
├─ docs/release-notes-v1.2.1.md
├─ docs/release-notes-v1.2.0.md
├─ docs/release-notes-v1.1.1.md
├─ docs/release-notes-v1.1.0.md
├─ rust-ui/                    Rust 前端源码（egui / eframe）
│  ├─ src/app.rs                页面、事件处理与状态
│  ├─ src/bridge.rs             拉起 Python 侧车
│  ├─ src/light_ui*.rs          亮色界面与各页面
│  └─ .cargo/config.toml        rsproxy 稀疏镜像（国内可选）
├─ ttlx_agent/                 Python Agent
│  ├─ agent.py / bridge.py      工作流与 JSONL 协议
│  ├─ bank.py / questions.py    题库
│  ├─ ai.py                     模型调用、缓存、重试
│  ├─ automation.py             Win32 + UI Automation
│  ├─ saved_answers.py          答案文件回读
│  ├─ winproc.py / edge_guard.py
│  ├─ codec.py                  TTLX 配置编解码
│  ├─ wlks.py / wlks_guide.py   MySQL 实操
│  ├─ storage.py               SQLite 存储、JSON 迁移、备份恢复
│  ├─ _vendor/                  comtypes / PyMySQL（含许可证）
│  └─ assets/read_answers32.ps1
├─ tests/                       自包含 pytest 测试
├─ pyproject.toml / requirements*.txt
├─ LICENSE                      MIT
└─ CHANGELOG.md
```

## 从源码构建

Python 部分无需编译。Rust 前端需要 Rust 工具链（推荐 stable MSVC + Visual Studio Build Tools / Windows SDK）：

```powershell
cd rust-ui
cargo build --release --locked
```

把生成的 `rust-ui\target\release\ttlx-studio.exe` 复制到项目根的 `bin\ttlx-studio.exe`，再运行该程序即可。`rust-ui\.cargo\config.toml` 配置了 `rsproxy.cn` 镜像；如果你的网络无法访问该镜像，可删除该配置文件或替换为 crates.io。

修改 Python 代码不需要重新编译 Rust；前端每次启动会从项目根加载 `ttlx_agent`。

## 测试

测试全部使用合成夹具或临时目录，不依赖私有题库。仅在需要真实练习 MySQL 服务或客户端 `TTLX.Model.dll` 时自动跳过集成测试。

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

在 Windows / Python 3.14 的开发机上：**97 passed, 3 skipped**。跳过项为 2 个需要 32 位 PowerShell / `TTLX.Model.dll` 的落盘回读测试，以及 1 个需要 6033 练习 MySQL 服务的集成测试；其余测试全部使用合成夹具或临时目录。v1.5.0 新增 `tests/test_storage_sqlite.py`（迁移保真与幂等、损坏 JSON 保护、CRUD、搜索分页、缓存合并、备份恢复、2 万题性能）。

## 已知边界

- 仅支持 Windows；客户端自动化依赖已观察到的 WinForms / UIA 控件布局，客户端大改版后可能需要调整 `automation.py`。
- 自动作答只支持 A–D 单选题；操作题需要自己完成。
- 客户端截图全黑（`WDA_EXCLUDEFROMCAPTURE`）时仍可依靠 UIA / Win32 文本读取。
- 点击后无新写入且没有历史映射时只能标为「待确认」，不会伪报验证通过。
- AI 答案可能出错；AI 来源记录带有 `origin=ai` 标记，解析仅作复习参考。
- Edge 保护会真正挂起 `TTStuentExam` 进程；正常退出或关闭窗口会恢复。异常强杀后重新启动客户端即可。
- TTLX 配置编解码只覆盖已验证的 `BinaryFormatter(List<string>)` 布局；修改前会自动生成 `.bak`。

## 参与贡献

欢迎提交 Issue 与 Pull Request。提交前请：

1. 不要附带 `data/`、`runs/`、API Key、日志或其他个人数据；
2. 运行 Python 测试；
3. 如果改动了 Rust 界面，说明构建与验证方式。

## 许可证

项目使用 [MIT License](LICENSE)。随项目内置的 `comtypes` 与 `PyMySQL` 遵循各自许可证，见 `ttlx_agent/_vendor/` 中的说明与许可证文件。
