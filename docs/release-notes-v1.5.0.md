# TTLX Studio v1.5.0

本地存储从「整文件 JSON」升级为 **SQLite 单文件 `data\ttlx.db`**，并给题库加上编辑、删除、批量操作与搜索分页。

## 为什么改

旧方案把全部题目放在一个 `questions.json` 里：每新增或修改 1 道题都要重新序列化并重写整个文件，题目越多越慢；文件损坏时旧代码会静默把它读成空题库，下一次保存就会覆盖原数据；也没有按 id 删除、编辑的入口，只能手改几十万字节的 JSON。

## 存储

- **SQLite 单文件**：`data\ttlx.db`，WAL 日志、显式事务、`PRAGMA user_version` 结构版本。题库按行存储，新增 / 修改 / 删除只写受影响的行。
- **表结构**：`questions`（统一题库，常用字段为真实列并建索引，嵌套结构保存在行内 JSON）、`bank_papers` / `bank_entries`（旧试卷库与查找索引）、`ai_cache`（仅无法归属的遗留缓存）、`runs`（运行索引）、`meta`（版本与迁移信息）。
- **自动迁移**：首次启动时把旧的 `questions.json / bank.json / ai_cache.json` 复制到 `data\backup-json-pre-sqlite-<时间>\`，在单个事务中导入并校验数量，失败则回滚；原 JSON 文件保留不删，由你确认新版无误后手动删除。迁移只做一次。
- **AI 缓存合并**：带题干和选项的缓存记录并入题库（只补空字段），消除同一答案在 `questions.json` 与 `ai_cache.json` 各存一份的问题；`ai_cache.json` 不再写入。
- **自动备份**：每日首次启动与首次迁移后自动备份到 `data\backups\ttlx-<时间>.db`，保留最近 10 份；恢复前自动再存一份 `pre-restore` 快照。

## 题库删改（界面 + CLI）

- 题库页：搜索框回车或点「搜索」走 SQLite 查询；类型筛选、上一页 / 下一页分页（每页 100 题）；左侧每题前有复选框，可「全选本页」「清空选择」「删除所选」（二次确认）；右侧「编辑」可改题干、选项、答案字母（自动重算正确选项文本，题目 ID 不变）、解析、口诀；「删除」单题需二次确认。
- MySQL 实操题：编辑可改标题、解析、口诀；任务与已保存解答仍按原逻辑展示。
- 命令行：

```powershell
python -S -m ttlx_agent questions --search 索引 --page 1
python -S -m ttlx_agent questions --show <id>
python -S -m ttlx_agent questions --edit <id> "{\"answer\":\"B\",\"explanation\":\"新的解析\"}"
python -S -m ttlx_agent questions --delete <id1> <id2>
python -S -m ttlx_agent questions --delete-query "关键词" --kind choice --yes
python -S -m ttlx_agent questions --export backup-questions.json
python -S -m ttlx_agent questions --import backup-questions.json [--replace]
python -S -m ttlx_agent storage
python -S -m ttlx_agent backup
python -S -m ttlx_agent backups
python -S -m ttlx_agent restore <备份文件>
```

## 性能（2 万道合成题实测）

| 操作 | 耗时 |
| --- | --- |
| 批量导入 20,000 题（单事务） | 约 2.4 秒 |
| 关键词搜索并分页 | 约 0.18 秒 |
| 修改 1 题 | 约 1 毫秒 |
| 删除 1 题 | 约 0.2 毫秒 |

## 升级提醒

- 首次启动 v1.5.0 会自动迁移并生成备份，请等待几秒；迁移期间不要同时启动两个 TTLX Studio 实例。
- 迁移后旧的 `questions.json / bank.json / ai_cache.json` 仍留在 `data\` 里，但新版不再读写它们；确认 v1.5.0 使用正常后可以手动删除旧 JSON，或保留作为离线备份。
- 回滚到 v1.4.0 时旧版会读取旧 JSON（其中不包含 v1.5.0 之后的编辑）；如需保留新修改，请先用 `questions --export` 导出。
- `config.json` 继续保留为独立小文件（含 API Key，不放进数据库）。
- `runs\<运行编号>\` 的报告与日志仍是普通文件，方便直接打开。

## 验证

- Python 全量：**97 passed, 3 skipped**。
- 测试实例数据副本迁移演练：649 题 / 386 条索引 / 6 份试卷 / 3 条冲突逐字段一致；重复迁移幂等；原 JSON 未被改写。
- Rust `cargo build --release` 成功；exe 4,874,240 字节，SHA-256 `82af3a4c3a7f96fd4f540d18ceac50431f02e729668de376871232f6f298c3fd`。
