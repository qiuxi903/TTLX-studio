# TTLX Studio v1.2.2

修复状态误连旧题数据库，并按 TTLX 实际「答案详情」补充 MySQL 时间戳列的判分兼容提示。

## 修复：MySQL 状态报「chinese_music_library 不存在」

- 题库里有更早收集的 WLKS 题 `chinese_music_library`，当前题是 TTLX 的 `db_ticket`；重新读取 db_ticket 时旧代码将其合并后仍留在旧列表位置，状态查询 `wlks_status` 取第一个实操题因而误连旧题数据库。
- `Agent._practical_record()` 未指定 id 时改为按 `collected_at` 选**最新**的 MySQL 实操题；重新读取并合并同一道题时，`QuestionStore.upsert()` 将它移动到题库首位。显式 question_id 的参考解答 / AI / SQL 仍使用指定题。
- 现场只读核实：TTLX 启动的 MySQL 5.7.43 在 3306 端口，数据库只有 `db_ticket` 等系统库，没有 `chinese_music_library`；是状态选错目标，不是练习库被重置。

## 按真实「答案详情」修正 AI 提示

- 实查 TTLX 的「答案详情」窗口：9 个得分点有 8 个满分，只有 `order_insert_audit` 表的得分 1.766667/3。
- 学生答案与标准答案的**唯一差异**是 `insert_time` 的 `Extra`：学生为 `(null)`，标准答案为 `on update CURRENT_TIMESTAMP`；题面只写了 `TIMESTAMP，不能为空`，没有明确要求自动更新。
- 因此这属于 TTLX 标准答案额外规定的判分习惯，不是整题做错。为拿满分，AI 提示词现在会提醒：此类题面的插入/记录时间 `TIMESTAMP` 列，显式写 `DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP`，同时在解析中说明平台判分习惯，实际「插入时间」语义建议仅 `DEFAULT CURRENT_TIMESTAMP`；如果题面明确给了其他默认值/更新规则，以题面为准。

## AI 解析 80 秒怎么看

- 80 秒不是崩溃，属于复杂九题答案 + 大输出预算 + 推理/接口排队时可能出现的偏慢耗时；不能仅凭这个数字判定接口异常。若只是偶尔一次，可先重试或用更快的非推理模型/更低延迟接口。v1.2.1 已把输出要求简洁化并显示实时已等待秒数；本版保留长超时和大输出上限，避免截断回归。

## 验证

- 新增测试覆盖新旧实操题排序、状态选择最新 `collected_at` 的题、提示词 TIMESTAMP 判分兼容说明。
- Python 全量及便携包/测试实例同步情况见 `对话记录.md`。
