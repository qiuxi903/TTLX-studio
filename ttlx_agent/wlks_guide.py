"""Worked reference solution for the WLKS MySQL practice task (db_bus).

This is a teaching guide: every step carries an explanation, the SQL that is
executed against the *practice* database, and (where the task asks for a file)
the answer file content.  Other WLKS questions can be analysed with the AI
helper or the SQL runner.
"""

from __future__ import annotations

from typing import Any


def build_guide(question: dict[str, Any]) -> dict[str, Any] | None:
    text = str(question.get("stem") or "")
    # Only the real nine-task db_bus question gets this guide; scoring output or
    # other texts that merely mention the same identifiers must not match.
    if len(question.get("tasks") or []) != 9 or not question.get("answer_folder"):
        return None
    if not ("答题说明" in text and "db_bus" in text and "t_admin" in text and "pro_GetDriverName" in text):
        return None
    steps: list[dict[str, Any]] = []

    def add(no: int, title: str, kind: str, explain: str, sql: list[str] | None = None, file: str | None = None, content: str | None = None) -> None:
        sql_list = sql or []
        display = "\n\n".join(s.rstrip(";") + ";" for s in sql_list)
        steps.append({
            "no": no, "title": title, "kind": kind, "explain": explain,
            "sql": sql_list, "sql_display": display,
            "file": file, "content": content,
        })

    add(
        1, "创建管理员表 t_admin", "sql",
        "id 为 INT(10) 主键且必须 AUTO_INCREMENT；username、password 均为 VARCHAR(20)。"
        "如果表已经存在但 id 没有自增属性（常见疏漏），用 ALTER TABLE 修正即可，不必删除已有数据。",
        sql=[
            "CREATE TABLE IF NOT EXISTS t_admin ("
            " id INT(10) NOT NULL AUTO_INCREMENT,"
            " username VARCHAR(20) DEFAULT NULL,"
            " password VARCHAR(20) DEFAULT NULL,"
            " PRIMARY KEY (id)"
            ") ENGINE=InnoDB DEFAULT CHARSET=utf8",
            "ALTER TABLE t_admin MODIFY COLUMN id INT(10) NOT NULL AUTO_INCREMENT",
        ],
    )
    add(
        2, "新增司机 10031 李常德", "sql",
        "按表结构给出 id、name、sex、age、salary 五个字段。使用 INSERT ... ON DUPLICATE KEY UPDATE 可重复执行，"
        "即使之前已经插入过也不会因主键冲突报错。",
        sql=[
            "INSERT INTO t_driver (id, name, sex, age, salary) VALUES "
            "(10031, '李常德', '男', 34, 7200) "
            "ON DUPLICATE KEY UPDATE name=VALUES(name), sex=VALUES(sex), age=VALUES(age), salary=VALUES(salary)"
        ],
    )
    add(
        3, "修改 10019 路公交的线路编号", "sql",
        "用 UPDATE ... SET ... WHERE ... 精确更新一行；WHERE 条件写公交编号 id = 10019，不能漏掉 WHERE。",
        sql=["UPDATE t_bus SET linenum = '572' WHERE id = 10019"],
    )
    add(
        4, "删除编号 10012 的发车记录", "sql",
        "发车记录在 t_attendance 表，编号字段是 id。DELETE 必须带 WHERE，否则会清空整张表。",
        sql=["DELETE FROM t_attendance WHERE id = 10012"],
    )
    add(
        5, "统计每个线路号码的公交数量 → tj11.txt", "file",
        "按 linenum 分组（GROUP BY），COUNT(*) 统计每组行数；列别名必须分别是「线路号码」「公交数量」。"
        "把这条 SELECT 语句保存到答题文件夹下的 tj11.txt，否则该题没有成绩。",
        file="tj11.txt",
        content=(
            "SELECT linenum AS `线路号码`, COUNT(*) AS `公交数量`\n"
            "FROM t_bus\n"
            "GROUP BY linenum;\n"
        ),
    )
    add(
        6, "查询 2023-08-01 的发车信息 → tj12.txt", "file",
        "发车表 t_attendance 分别关联公交表 t_bus、司机表 t_driver。日期条件用 DATE(starttime) = '2023-08-01'；"
        "四个列别名依次为「公交车牌号」「线路号码」「司机姓名」「发车时间」。把 SELECT 保存到 tj12.txt。",
        file="tj12.txt",
        content=(
            "SELECT b.platenum AS `公交车牌号`, b.linenum AS `线路号码`, d.name AS `司机姓名`, a.starttime AS `发车时间`\n"
            "FROM t_attendance a\n"
            "JOIN t_bus b ON a.b_id = b.id\n"
            "JOIN t_driver d ON a.d_id = d.id\n"
            "WHERE DATE(a.starttime) = '2023-08-01';\n"
        ),
    )
    add(
        7, "创建视图 v_attendance", "sql",
        "视图把三表连接的结果固定下来。CREATE OR REPLACE VIEW 可重复执行；五个列别名依次为「发车编号」「公交车牌号」「公交线路号码」「司机姓名」「发车时间」。",
        sql=[
            "CREATE OR REPLACE VIEW v_attendance AS "
            "SELECT a.id AS `发车编号`, b.platenum AS `公交车牌号`, b.linenum AS `公交线路号码`, "
            "d.name AS `司机姓名`, a.starttime AS `发车时间` "
            "FROM t_attendance a "
            "JOIN t_bus b ON a.b_id = b.id "
            "JOIN t_driver d ON a.d_id = d.id"
        ],
    )
    trigger_body = (
        "\nBEGIN\n"
        "      INSERT INTO t_driver_audit (d_id, delete_time) VALUES (OLD.id, NOW());\n"
        "END;\n"
    )
    add(
        8, "创建删除触发器 driver_delete", "sql_file",
        "BEFORE DELETE 触发器可以读取即将被删除的旧行 OLD：OLD.id 是司机编号，NOW() 是删除时间戳。"
        "触发器动作为 INSERT INTO t_driver_audit(d_id, delete_time) VALUES (OLD.id, NOW())。"
        "同时把 trigger.txt 中的【？】占位替换成完整语句。",
        sql=[
            "CREATE TABLE IF NOT EXISTS t_driver_audit (d_id INT(11) DEFAULT NULL, delete_time TIMESTAMP NULL DEFAULT NULL) ENGINE=InnoDB DEFAULT CHARSET=utf8",
            "DROP TRIGGER IF EXISTS driver_delete",
            "CREATE TRIGGER driver_delete BEFORE DELETE ON t_driver FOR EACH ROW "
            "BEGIN INSERT INTO t_driver_audit (d_id, delete_time) VALUES (OLD.id, NOW()); END",
        ],
        file="trigger.txt",
        content=trigger_body,
    )
    procedure_body = (
        "\nBEGIN\n"
        "    SELECT d.name INTO driver_name\n"
        "    FROM t_attendance a\n"
        "    JOIN t_bus b ON b.id = a.b_id\n"
        "    JOIN t_driver d ON d.id = a.d_id\n"
        "    WHERE b.platenum = in_platenum\n"
        "    LIMIT 1;\n"
        "END ;\n"
    )
    add(
        9, "创建存储过程 pro_GetDriverName", "sql_file",
        "输入参数 in_platenum 是车牌号，输出参数 driver_name 用来带回司机姓名。"
        "三表连接条件分别是 b.id = a.b_id、d.id = a.d_id；过滤条件是 b.platenum = in_platenum。"
        "用 SELECT d.name INTO driver_name 把查询结果写入输出参数，LIMIT 1 只取其中一名司机。"
        "同时补全 procedure.txt 中的【？】占位。",
        sql=[
            "DROP PROCEDURE IF EXISTS pro_GetDriverName",
            "CREATE PROCEDURE pro_GetDriverName(IN in_platenum VARCHAR(20), OUT driver_name VARCHAR(50)) "
            "BEGIN SELECT d.name INTO driver_name FROM t_attendance a "
            "JOIN t_bus b ON b.id = a.b_id JOIN t_driver d ON d.id = a.d_id "
            "WHERE b.platenum = in_platenum LIMIT 1; END",
        ],
        file="procedure.txt",
        content=procedure_body,
    )
    return {
        "title": "db_bus 公交管理系统 · MySQL 实操参考解答",
        "database": "db_bus",
        "answer_folder": question.get("answer_folder") or "",
        "note": "参考解答按题目 1–9 的顺序排列。数据库操作会真实写入当前练习用 MySQL；写文件前会自动备份到 .bak-时间戳。",
        "steps": steps,
    }
