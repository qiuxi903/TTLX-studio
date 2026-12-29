# TTLX Studio v1.3.1

修复 MySQL 计数查询被 TTLX/WLKS 关键词判分误判的问题，并纠正已保存的 db_bus 答案。

## 实际错在哪里

读取 K_CLIENT 的 97.3 分成绩明细：

- MySQL 第 1 题线上教育 `db_education`：**50/50 满分**。
- MySQL 第 2 题公交管理 `db_bus`：**47.3/50**；仅第 6 题保存的 `cx3.txt` 两处校验失败：
  - `【文件】【cx3.txt】【关键语句】【COUNT(*) 或 count(*)】【×】`
  - `【执行】【SELECT dname '司机姓名', COUNT(*) as ...】【验证】【文件】【cx3.txt】【×】`
- 原因是当时 AI 生成/保存的答案是 `COUNT(a.aid)`。它语义上能正确排除 NULL，但判分器检查字面关键词 `COUNT(*)`，所以扣了 2.7 分。

## 修复

- AI 提示词新增 TTLX/WLKS 判分规则：统计行数/次数/数量必须写 `COUNT(*)`，不要用 `COUNT(字段)` 或 `COUNT(1)` 代替；保留题面/模板已有的函数、表名、列名和别名。
- 题库里已保存的错误 db_bus 答案 `wlks-mysql-ce93c85209dd` 已纠正，`cx3.txt` 与 Markdown 现在使用：

```sql
SELECT d.dname AS 司机姓名, COALESCE(a.cnt, 0) AS 发车次数
FROM t_driver d
LEFT JOIN (
  SELECT did, COUNT(*) AS cnt FROM t_attendance GROUP BY did
) a ON d.did = a.did;
```

这样既包含平台要求的 `COUNT(*)`，又保留没有发车记录的司机显示 0 的正确语义。修改前已备份原题库为 `questions.json.bak-20261229-2116-db_bus-wrong-answer`。

## 使用提醒

- 已结束的考试成绩无法由本地修改恢复；这次修复用于之后遇到同一题时，题库离线答案不会再重复这个错误。
- 修改缓存时正在运行的旧 TTLX Studio 仍在内存里持有旧答案，请关闭后重新启动，才会加载纠正后的题库答案。
- 若后续还有 `COUNT(*)` 这类判分关键字问题，优先按题面/平台明确要求书写，即使别的等价写法语义正确也可能被关键词校验判错。
