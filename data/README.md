# data/ —— 运行时用户数据

本目录在仓库中保持空白。TTLX Studio 首次启动时会自动创建所需文件（v1.5.0 起主存储为 SQLite）：

| 文件 | 首次启动时 | 说明 |
| --- | --- | --- |
| `ttlx.db` | 自动创建 | **SQLite 主存储**：统一题库、旧试卷索引、遗留 AI 缓存、运行索引 |
| `ttlx.db-wal` / `ttlx.db-shm` | 运行时存在 | SQLite WAL 日志与共享内存，正常关闭后合并 |
| `backups/` | 首次启动 / 备份时创建 | 自动与手动数据库备份（保留最近 10 份） |
| `config.json` | 保存设置时创建 | 本机设置，包含 API Key（明文 JSON）；请勿分享或提交 |
| `bridge.log` | 前端启动后追加 | Rust 与 Python 桥的运行日志 |
| `questions.json` / `bank.json` / `ai_cache.json` | 仅旧版存在 | v1.5.0 首次启动会自动备份到 `backup-json-pre-sqlite-<时间>/` 后迁移；原文件不再写入，可手动删除 |
| `runs/`（项目根） | 首次运行后创建 | 每次练习的扫描、答案、校验与 Markdown 报告 |

这些文件（除本 README 外）都已被 `.gitignore` 排除。发布前可使用下面的命令确认工作区没有带出个人数据：

```powershell
git status --short --ignored
```

不要从别人的机器复制 `data/config.json` 到公开仓库；每个使用者应填写自己的 API Key。
