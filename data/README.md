# data/ —— 运行时用户数据

本目录在仓库中保持空白。TTLX Studio 首次启动时会自动创建所需文件：

| 文件 | 首次启动时 | 说明 |
| --- | --- | --- |
| `bank.json` | 自动创建 | 空题库（`papers: []`）；仅当显式设置 `TTLX_LEGACY_DIR` 并执行 `bank --rebuild` 时才会导入旧版历史试卷 |
| `questions.json` | 自动创建 | 按题目组织的统一题库：空题库起步，AI 成功解出的选择题会自动收录 |
| `config.json` | 保存设置时创建 | 本机设置，包含 API Key（明文 JSON）；请勿分享或提交 |
| `ai_cache.json` | 首次 AI 调用后创建 | AI 答案缓存，含题干与选项 |
| `bridge.log` | 前端启动后追加 | Rust 与 Python 桥的运行日志 |

这些文件（除本 README 外）都已被 `.gitignore` 排除。发布前可使用下面的命令确认工作区没有带出个人数据：

```powershell
git status --short --ignored
```

不要从别人的机器复制 `data/config.json` 到公开仓库；每个使用者应填写自己的 API Key。
