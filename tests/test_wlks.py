"""WLKS MySQL practice adapter tests (parsing, guide, real MySQL integration on a temp DB)."""

from __future__ import annotations

import json
import os
import uuid
from pathlib import Path

import pytest

from ttlx_agent.questions import QuestionStore, flatten_bank
from ttlx_agent.wlks import WlksError, apply_guide, build_guide, mysql_status, parse_question, read_current_text, run_sql
from ttlx_agent.wlks_guide import build_guide as guide_from_record

SAMPLE = """<<答题说明>>
使用下面的答题工具进行试题作答，相关答题文件在“MySQL和PHP答题文件夹”中查找。
需要保存的文件必须保存在“MySQL和PHP答题文件夹”下，答题文件夹为“C:\\Exam\\00000000\\MYS\\01”。
MySQL连接地址为localhost
MySQL登录用户名为root
MySQL端口号为6033或3306
MySQL密码为空
---------------------------------------------------------------------------
公交管理系统数据库db_bus包含了t_driver司机表、t_bus公交表和t_attendance发车表
1、创建一个管理员表，名称为”t_admin”,字段如下
字段名称        类型        长度        需求
id（管理员编号）        int        10        主键，自动增长
2、添加一个司机信息，司机编号10031、司机姓名‘李常德’、性别‘男’、年龄34、薪资7200。
3、修改公交编号为10019的公交，线路编号修改为572。
4、删除编号为10012的发车记录。
5、用sql语句查询每个线路号码的公交数量，分别用列名：线路号码，公交数量。
（注意: 请将该查询语句以tj11.txt为文件名保存在考试文件夹中，否则没有成绩）
6、用sql语句查询2023年8月1日的发车信息，列名分别为：公交车牌号、线路号码、司机姓名、发车时间
7、创建视图名称为v_attendance。要求显示发车信息，列名分别为：发车编号、公交车牌号、公交线路号码、司机姓名、发车时间。
8、在试题文件中已经给出了创建触发器的部分语句的文件trigger.txt，请参考文件trigger.txt的内容根据题干要求作答，删除【？】填空标志后（每一个标识标识代表一个空）补充完整空缺的内容，要求创建一个触发器 driver_delete，该触发器将在从 t_driver 表中删除记录之前自动执行。触发器的功能是记录被删除的司机的 ID 和删除发生的时间戳。被删除的记录信息将被保存在一个名为 t_driver_audit 的表中；创建触发器保存在数据库中。
9、在试题文件中已经给出了创建存储过程的部分语句的文件procedure.txt，请打开文件procedure.txt根据题干要求作答，删除【？】填空标志后（每一个标识标识代表一个空）补充完整空缺的内容，要求创建一个名称为pro_GetDriverName存储过程，该存储过程接受一个输入参数 in_platenum，类型为 VARCHAR(20)，代表要查询的公交车牌号，能够根据输入的公交车牌号快速检索并输出与该车牌号关联的其中一名司机姓名，即有一个输出参数 driver_name，类型为 VARCHAR(50)，用于输出查询到的司机姓名，创建存储过程保存在数据库中。
"""

TTLX_TITLE = (
    "<<答题说明>>\r\n"
    "按“答题”按钮打开Navicat，当前试题文件夹为"
    "“C:\\TTLX\\TTLXExercise\\demo-student\\20261229\\QQ0000-0001\\MYSQLDB\\1”。\r\n"
)

# Synthetic TTLX MySQL page.  It follows the real page's control/text layout
# without copying any live exercise or personal data.
TTLX_QUESTION = """---------------------------------------------------------------------------
注意事项：
请利用图形化管理界面或者MySQL命令行工具，在指定的试题数据库中进行答题。
MySQL连接地址为localhost
MySQL登录用户名为root
MySQL端口号为3306
MySQL密码为空
---------------------------------------------------------------------------
在数据库 db_class 中包含了 tb_student 学生表和 tb_score 成绩表。
上述数据库及数据表已经创建，请按要求完成以下操作。
1. 创建一个日志表 tb_log，lno int(11) 自动增长主键，sname varchar(255) 非空。
2. 在 tb_score 中添加一条记录：学号 1，课程 SQL，分数 95。
3. 删除 tb_score 中学号为 2 的记录。
4. 为 tb_score 的 stuid 字段增加外键约束 fk_student。
5. 查询每名学生的总成绩，要求显示学生姓名、总成绩。
（注意: 请将该语句以tj11.sql为文件名保存在考生文件夹中，否则没有成绩）
6. 查询每门课程的平均分并按平均分倒序排序。
7. 创建查询成绩大于 60 的视图 v_pass。
8. 补全触发器文件，在插入学生前写日志。
（在考生文件夹中“触发器.txt”已经给出部分程序）
9. 补全存储过程文件，按学生编号计算总成绩。
（在考生文件夹中“存储过程.txt”已经给出部分程序）
"""


def test_parse_ttlx_mysql_question_text():
    q = parse_question(TTLX_TITLE + TTLX_QUESTION, client="ttlx")
    assert q["kind"] == "mysql_practical" and q["database"] == "db_class"
    assert q["answer_folder"] == r"C:\TTLX\TTLXExercise\demo-student\20261229\QQ0000-0001\MYSQLDB\1"
    assert len(q["tasks"]) == 9 and [t["no"] for t in q["tasks"]] == list(range(1, 10))
    assert q["tasks"][0]["no"] == 1 and "自动增长主键" in q["tasks"][0]["text"]
    assert q["tasks"][8]["no"] == 9 and "存储过程文件" in q["tasks"][8]["text"]
    assert q["mysql"]["ports"] == [3306] and q["mysql"]["password"] == ""
    assert q["mysql"]["host"] == "localhost" and q["mysql"]["user"] == "root"
    assert q["sources"] == ["TTLX · 学生端"] and q["source_ids"] == ["TTLX"]
    assert q["client"] == "ttlx" and q["id"].startswith("wlks-mysql-")
    assert q["intro"].startswith("<<答题说明>>") and "MySQL连接地址为localhost" in q["intro"]
    assert "db_class" in q["intro"] and "1. 创建一个日志表" not in q["intro"]
    assert len(q["intro"].splitlines()) < len(q["stem"].splitlines())
    assert build_guide(q) is None  # no db_bus worked guide for a TTLX exam database
    unquoted = TTLX_TITLE.replace("文件夹为“", "文件夹：").replace("”。", "\r\n")
    assert parse_question(unquoted + TTLX_QUESTION, client="ttlx")["answer_folder"] == q["answer_folder"]


def test_read_ttlx_page_extracts_title_and_question_via_uia(monkeypatch):
    from types import SimpleNamespace

    from ttlx_agent import wlks as wm
    from ttlx_agent.automation import TTLXClient

    # TTLX leaves previously visited panels in the same RawView tree.  The
    # active MySQL panel is first; a longer stale panel must not win by length.
    stale_title = "<<答题说明>>\n当前试题文件夹为“C:\\TTLX\\TTLXExercise\\stale\\WIN\\1”。"
    stale_question = TTLX_QUESTION.replace("db_class", "db_stale") + "\n" + "（过期页面填充）" * 80
    nodes = [
        {"name": TTLX_QUESTION, "automation_id": "txtQuestion", "control_type": 50004},
        {"name": TTLX_TITLE, "automation_id": "txtTitle", "control_type": 50004},
        {"name": "A. 不是 MySQL 实操题干", "automation_id": "", "control_type": 50013},
        {"name": stale_question, "automation_id": "txtQuestion", "control_type": 50004},
        {"name": stale_title, "automation_id": "txtTitle", "control_type": 50004},
    ]
    monkeypatch.setattr(wm, "_pid_top_windows", lambda pid: [4321])
    monkeypatch.setattr(wm, "_u", SimpleNamespace(IsWindowVisible=lambda hwnd: True))
    monkeypatch.setattr(wm, "_window_title", lambda hwnd: "StartExam")
    monkeypatch.setattr(
        TTLXClient, "_native_snapshot",
        lambda self, hwnd: ({"x": 0, "y": 0, "w": 1920, "h": 1040}, []),
    )
    monkeypatch.setattr(
        TTLXClient, "_collect_nodes",
        lambda self, hwnd: ({"x": 0, "y": 0, "w": 1920, "h": 1040}, nodes),
    )
    raw = wm._read_ttlx_current_text({"pid": 99, "name": "TTStuentExam.exe"})
    assert raw["client"] == "ttlx" and raw["pid"] == 99
    assert raw["source_label"] == "TTLX · 学生端" and raw["control_id"] == "txtQuestion+txtTitle"
    normalized_title = TTLX_TITLE.replace("\r\n", "\n").strip()
    assert raw["text"] == normalized_title + "\n" + TTLX_QUESTION.strip()
    assert wm.parse_question(raw["text"], client="ttlx")["database"] == "db_class"
    assert "db_stale" not in raw["text"]
    assert raw["window_title"] == "StartExam"


def test_read_ttlx_native_fast_path_returns_active_pair_without_uia(monkeypatch):
    from types import SimpleNamespace

    from ttlx_agent import wlks as wm
    from ttlx_agent.automation import TTLXClient

    stale_title = "<<答题说明>>\n当前试题文件夹为“C:\\TTLX\\TTLXExercise\\stale\\MYSQLDB\\1”。"
    stale_question = TTLX_QUESTION.replace("db_class", "db_stale") + "\n（旧面板）" * 60
    native_nodes = [
        {"control_type": 50004, "name": TTLX_QUESTION},
        {"control_type": 50004, "name": TTLX_TITLE},
        {"control_type": 50004, "name": stale_question},
        {"control_type": 50004, "name": stale_title},
    ]
    monkeypatch.setattr(wm, "_pid_top_windows", lambda pid: [4321])
    monkeypatch.setattr(wm, "_u", SimpleNamespace(IsWindowVisible=lambda hwnd: True))
    monkeypatch.setattr(wm, "_window_title", lambda hwnd: "StartExam")
    monkeypatch.setattr(
        TTLXClient, "_native_snapshot",
        lambda self, hwnd: ({"x": 0, "y": 0, "w": 1920, "h": 1040}, native_nodes),
    )

    def uia_must_not_be_used(self, hwnd):
        raise AssertionError("active native MySQL pair should avoid the full UIA walk")

    monkeypatch.setattr(TTLXClient, "_collect_nodes", uia_must_not_be_used)
    raw = wm._read_ttlx_current_text({"pid": 99, "name": "TTStuentExam.exe"})
    assert raw["control_id"] == "native:txtQuestion+txtTitle"
    assert raw["text"] == TTLX_TITLE.replace("\r\n", "\n").strip() + "\n" + TTLX_QUESTION.strip()
    assert wm.parse_question(raw["text"], client="ttlx")["database"] == "db_class"


def test_read_current_text_uses_ttlx_and_falls_back_to_wlks_on_choice_page(monkeypatch):
    from ttlx_agent import wlks as wm

    clients = [
        {"pid": 1, "name": "TTStuentExam.exe", "kind": "ttlx", "label": "TTLX · 学生端"},
        {"pid": 2, "name": "K_CLIENT.EXE", "kind": "wlks", "label": "WLKS · K_CLIENT"},
    ]
    monkeypatch.setattr(wm, "find_mysql_clients", lambda config=None: clients)
    monkeypatch.setattr(
        wm, "_read_ttlx_current_text",
        lambda proc: {"client": "ttlx", "process": proc["name"], "text": TTLX_TITLE + TTLX_QUESTION},
    )

    def should_not_read_wlks(proc):
        raise AssertionError("WLKS must not win when TTLX already has a valid MySQL page")

    monkeypatch.setattr(wm, "_read_wlks_current_text", should_not_read_wlks)
    raw = wm.read_current_text()
    assert raw["client"] == "ttlx" and raw["source_label"] == "TTLX · 学生端"
    assert wm.parse_question(raw["text"], client="ttlx")["answer_folder"].startswith("C:\\TTLX\\")

    def ttlx_choice_page(proc):
        raise wm.WlksError("TTLX 正在运行，但没有读取到 MySQL 实操题目文本（请确认当前在 MySQL 做题页）")

    monkeypatch.setattr(wm, "_read_ttlx_current_text", ttlx_choice_page)
    monkeypatch.setattr(
        wm, "_read_wlks_current_text",
        lambda proc: {"client": "wlks", "process": proc["name"], "text": SAMPLE},
    )
    raw = wm.read_current_text()
    assert raw["client"] == "wlks" and raw["source_label"] == "WLKS · K_CLIENT"


def test_read_and_collect_registers_ttlx_source_and_folder(tmp_path, monkeypatch):
    from ttlx_agent import wlks as wm

    seen = {}

    def fake_read(config=None):
        seen["config"] = config
        return {"client": "ttlx", "process": "TTStuentExam.exe", "text": TTLX_TITLE + TTLX_QUESTION}

    monkeypatch.setattr(wm, "read_current_text", fake_read)
    store = QuestionStore(tmp_path / "questions.json")
    cfg = {"client": {"process_name": "TTStuentExam"}}
    q = wm.read_and_collect(store, cfg)
    assert seen["config"] is cfg and q["sources"] == ["TTLX · 学生端"]
    assert q["source_ids"] == ["TTLX"] and q["source_process"] == "TTStuentExam.exe"
    saved = store.get(q["id"])
    assert saved and saved["answer_folder"].endswith("\\MYSQLDB\\1") and saved["database"] == "db_class"
    assert saved["mysql"]["ports"] == [3306]


def test_repeated_collect_returns_the_stored_merged_id(tmp_path, monkeypatch):
    from ttlx_agent import wlks as wm

    current = {"text": TTLX_TITLE + TTLX_QUESTION}
    monkeypatch.setattr(
        wm, "read_current_text",
        lambda config=None: {"client": "ttlx", "process": "TTStuentExam.exe", "text": current["text"]},
    )
    store = QuestionStore(tmp_path / "questions.json")
    first = wm.read_and_collect(store)
    # A new session/day changes the answer-folder GUID and therefore the raw
    # text hash, while database + task content still identify the same
    # practical question.  The merge keeps the original id; read_and_collect
    # must return that stored id (not the fresh hash) for UI guide/AI calls.
    current["text"] = TTLX_TITLE.replace("QQ0000-0001", "QQ9999-9999") + TTLX_QUESTION
    fresh_hash = wm.parse_question(current["text"], client="ttlx")["id"]
    second = wm.read_and_collect(store)
    assert fresh_hash != first["id"]
    assert second["id"] == first["id"]
    assert store.get(second["id"]) is not None
    assert store.get(fresh_hash) is None
    assert len([q for q in store.items if q.get("kind") == "mysql_practical"]) == 1
    assert second["answer_folder"].endswith("QQ9999-9999\\MYSQLDB\\1")
    assert second.get("intro")
    # Re-collected practical question is the newest one and must be at the
    # front so status / default SQL actions target the current database.
    assert store.items[0]["id"] == second["id"]


def test_agent_practical_lookup_recovers_stale_id_after_merge(tmp_path, monkeypatch):
    from ttlx_agent.agent import Agent
    from ttlx_agent.config import Config

    monkeypatch.setenv("TTLX_HOME", str(tmp_path))
    monkeypatch.setenv("TTLX_LEGACY_DIR", str(tmp_path / "_no_legacy"))
    agent = Agent(config=Config(tmp_path / "config.json"))
    record = parse_question(TTLX_TITLE + TTLX_QUESTION, client="ttlx")
    agent.questions.upsert(record)
    # Simulates a UI request already in-flight with a fresh hash id that lost
    # the merge race; guide / AI must use the most recent practical record.
    assert agent._practical_record("wlks-mysql-not-the-stored-id")["id"] == record["id"]
    assert agent._practical_record(record["id"])["id"] == record["id"]


def test_agent_practical_lookup_prefers_latest_collected_over_list_position(tmp_path, monkeypatch):
    from ttlx_agent.agent import Agent
    from ttlx_agent.config import Config

    monkeypatch.setenv("TTLX_HOME", str(tmp_path))
    monkeypatch.setenv("TTLX_LEGACY_DIR", str(tmp_path / "_no_legacy"))
    agent = Agent(config=Config(tmp_path / "config.json"))
    old = parse_question(SAMPLE, client="wlks")
    old["collected_at"] = "2026-12-29T18:39:03"
    new = parse_question(TTLX_TITLE + TTLX_QUESTION, client="ttlx")
    new["collected_at"] = "2026-12-29T19:40:36"
    # Deliberately mimic the bad legacy order: older WLKS record first even
    # though the newer TTLX db_ticket question is the active practice DB.
    agent.questions.data["items"] = [old, new]
    picked = agent._practical_record()
    assert picked["id"] == new["id"] and picked["database"] == "db_class"
    assert picked["id"] != old["id"]


def test_parse_wlks_question_text():
    q = parse_question(SAMPLE)
    assert q["kind"] == "mysql_practical" and q["database"] == "db_bus"
    assert q["answer_folder"] == r"C:\Exam\00000000\MYS\01"
    assert len(q["tasks"]) == 9
    assert q["tasks"][0]["no"] == 1 and "自动增长" in q["tasks"][0]["text"]
    assert q["tasks"][7]["no"] == 8 and "driver_delete" in q["tasks"][7]["text"]
    assert q["tasks"][8]["no"] == 9 and "pro_GetDriverName" in q["tasks"][8]["text"]
    assert q["mysql"]["ports"] == [6033, 3306] and q["mysql"]["password"] == ""
    assert q["id"].startswith("wlks-mysql-")


def test_guide_steps_are_complete():
    q = parse_question(SAMPLE)
    g = build_guide(q)
    assert g and len(g["steps"]) == 9
    steps = {s["no"]: s for s in g["steps"]}
    assert steps[1]["sql"][0].startswith("CREATE TABLE IF NOT EXISTS t_admin") and "AUTO_INCREMENT" in steps[1]["sql"][0]
    assert "ALTER TABLE t_admin" in steps[1]["sql"][1]
    assert "ON DUPLICATE KEY UPDATE" in steps[2]["sql"][0]
    assert steps[5]["file"] == "tj11.txt" and "GROUP BY linenum" in steps[5]["content"]
    assert steps[6]["file"] == "tj12.txt" and "2023-08-01" in steps[6]["content"] and "公交车牌号" in steps[6]["content"]
    assert "CREATE OR REPLACE VIEW v_attendance" in steps[7]["sql"][0]
    assert steps[8]["file"] == "trigger.txt" and "OLD.id" in steps[8]["content"] and "NOW()" in steps[8]["content"] and "【？】" not in steps[8]["content"]
    assert "BEFORE DELETE ON t_driver" in steps[8]["sql"][2]
    assert steps[9]["file"] == "procedure.txt" and "INTO driver_name" in steps[9]["content"] and "LIMIT 1" in steps[9]["content"] and "【？】" not in steps[9]["content"]
    assert "CREATE PROCEDURE pro_GetDriverName(IN in_platenum VARCHAR(20), OUT driver_name VARCHAR(50))" in steps[9]["sql"][1]
    assert "b.platenum = in_platenum" in steps[9]["sql"][1]


def test_flat_question_store_merges_sources_and_preserves_mysql(tmp_path):
    options = ["A. 选项甲", "B. 选项乙", "C. 选项丙", "D. 选项丁"]
    q1 = {"q": 1, "stem": "合成题目一：请选择正确选项。", "options": options, "answer": "B", "pick": "选项乙",
          "explanation": "", "mnemonic": ""}
    q2 = {"q": 2, "stem": "合成题目二：请选择正确选项。", "options": options, "answer": "C", "pick": "选项丙",
          "explanation": "", "mnemonic": ""}
    bank = {"papers": [
        {"id": "p1", "title": "合成卷一", "questions": [q1, q2]},
        {"id": "p2", "title": "合成卷二", "questions": [dict(q1)]},
    ]}
    flat = flatten_bank(bank)
    assert len(flat) == 2
    assert all(x["kind"] == "choice" for x in flat)
    assert any(len(x["sources"]) > 1 for x in flat)
    store = QuestionStore(tmp_path / "questions.json")
    store.sync_choice_from_bank(bank)
    q = parse_question(SAMPLE)
    q["guide_available"] = True
    store.upsert(q)
    assert store.stats()["total"] == 3 and store.stats()["mysql_practical"] == 1
    # Re-syncing choice questions must keep collected MySQL practical questions.
    store.sync_choice_from_bank(bank)
    assert store.get(q["id"]) is not None and store.stats()["total"] == 3


def test_wlks_ai_analysis_uses_large_token_budget_and_long_timeout(tmp_path, monkeypatch):
    from ttlx_agent.agent import Agent, WLKS_ANALYSIS_MAX_TOKENS, WLKS_ANALYSIS_TIMEOUT_SECONDS
    from ttlx_agent import agent as agent_module
    from ttlx_agent.config import Config

    monkeypatch.setenv("TTLX_HOME", str(tmp_path))
    monkeypatch.setenv("TTLX_LEGACY_DIR", str(tmp_path / "_no_legacy"))
    cfg = Config(tmp_path / "config.json")
    cfg.data["ai"]["api_key"] = "test-key"
    cfg.data["ai"]["timeout"] = 60.0
    agent = Agent(config=cfg)
    record = parse_question(SAMPLE)
    record["tasks"] = record["tasks"][:1]  # one executable plan step in this budget-focused test
    agent.questions.upsert(record)

    calls = {}

    def fake_chat(messages, settings, *, max_tokens=900):
        calls["messages"] = messages
        calls["settings"] = dict(settings)
        calls["max_tokens"] = max_tokens
        return json.dumps({
            "markdown": "## 解析\n\n```sql\nSELECT 1;\n```",
            "steps": [{"no": 1, "title": "合成步骤", "sql": ["SELECT 1"], "file": None, "content": None}],
        }, ensure_ascii=False), {"model": "mock", "latency_ms": 123, "max_tokens": max_tokens}

    monkeypatch.setattr(agent_module.ai_module, "chat_completion", fake_chat)
    monkeypatch.setattr(agent_module.wlks_module, "get_schema_text", lambda config, rec: "CREATE TABLE t_driver (id INT);")
    result = agent.wlks_ai_analyze(record["id"])

    assert result["ok"] is True and result["truncated"] is False
    assert result["apply_ready"] is True and result["plan_steps"] == 1
    assert result["plan_summary"][0]["sql_count"] == 1
    assert "SELECT 1" in result["markdown"]
    assert calls["max_tokens"] == WLKS_ANALYSIS_MAX_TOKENS >= 16384
    assert calls["settings"]["timeout"] >= WLKS_ANALYSIS_TIMEOUT_SECONDS >= 240.0
    assert "MySQL" in calls["messages"][0]["content"]


def test_wlks_ai_analysis_marks_truncated_partial_output(tmp_path, monkeypatch):
    from ttlx_agent.agent import Agent
    from ttlx_agent import agent as agent_module
    from ttlx_agent.config import Config

    monkeypatch.setenv("TTLX_HOME", str(tmp_path))
    monkeypatch.setenv("TTLX_LEGACY_DIR", str(tmp_path / "_no_legacy"))
    cfg = Config(tmp_path / "config.json")
    cfg.data["ai"]["api_key"] = "test-key"
    agent = Agent(config=cfg)
    record = parse_question(SAMPLE)
    agent.questions.upsert(record)

    monkeypatch.setattr(agent_module.wlks_module, "get_schema_text", lambda config, rec: "")
    monkeypatch.setattr(
        agent_module.ai_module,
        "chat_completion",
        lambda *args, **kwargs: ("只写了一半", {"model": "mock", "latency_ms": 1, "truncated": True, "max_tokens": 32768}),
    )
    result = agent.wlks_ai_analyze(record["id"])
    assert result["ok"] is True and result["truncated"] is True
    assert result["apply_ready"] is False and result["plan_error"]
    assert "只写了一半" in result["markdown"] and "可能不完整" in result["markdown"]


def test_ai_plan_parser_accepts_fenced_json_and_drops_empty_steps():
    from ttlx_agent.wlks import normalize_ai_plan
    raw = "```json\n" + json.dumps({
        "markdown": "解析",
        "steps": [
            {"no": 2, "title": "写文件", "sql": [], "file": "tj11.txt", "content": "SELECT 1;\n"},
            {"no": 1, "title": "改数据", "sql": ["UPDATE t SET x=1;"], "file": None, "content": None},
            {"no": 3, "title": "只有说明", "sql": [], "file": None, "content": None},
        ],
    }, ensure_ascii=False) + "\n```"
    plan = normalize_ai_plan(raw)
    assert [s["no"] for s in plan["steps"]] == [1, 2]
    assert plan["steps"][1]["file"] == "tj11.txt" and plan["steps"][1]["sql"] == []
    assert plan["markdown"] == "解析"


def test_apply_ai_plan_executes_sql_writes_files_and_backs_up(tmp_path, monkeypatch):
    from ttlx_agent import wlks as wlks_module
    from ttlx_agent.questions import QuestionStore

    folder = tmp_path / "answer"
    folder.mkdir()
    (folder / "tj11.txt").write_text("old content", encoding="utf-8")
    record = parse_question(SAMPLE)
    record["answer_folder"] = str(folder)
    store = QuestionStore(tmp_path / "questions.json")
    store.upsert(record)
    steps = [
        {"no": 1, "title": "更新", "sql": ["UPDATE t SET x=1", "UPDATE t SET x=2"], "file": None, "content": None},
        {"no": 2, "title": "查询文件", "sql": [], "file": "tj11.txt", "content": "SELECT 11;\n"},
        {"no": 3, "title": "SQL+文件", "sql": ["SELECT 1"], "file": "tj12.txt", "content": "SELECT 12;\n"},
    ]
    executed = []
    class Cursor:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def execute(self, sql): executed.append(sql)
    class Conn:
        closed = False
        def cursor(self): return Cursor()
        def close(self): self.closed = True
    conn = Conn()
    monkeypatch.setattr(wlks_module, "_connect", lambda config, record: (conn, 3306))
    with pytest.raises(wlks_module.WlksError):
        wlks_module.apply_ai_plan(store, {}, record["id"], steps, confirm=False)
    assert executed == [] and (folder / "tj11.txt").read_text(encoding="utf-8") == "old content"
    res = wlks_module.apply_ai_plan(store, {}, record["id"], steps, confirm=True)
    assert res["ok"] is True and len(res["results"]) == 3
    assert executed == ["UPDATE t SET x=1", "UPDATE t SET x=2", "SELECT 1"]
    assert (folder / "tj11.txt").read_text(encoding="utf-8") == "SELECT 11;\n"
    assert (folder / "tj12.txt").read_text(encoding="utf-8") == "SELECT 12;\n"
    assert conn.closed is True
    backup = next(p for p in folder.iterdir() if p.name.startswith("tj11.txt.bak-"))
    assert backup.read_text(encoding="utf-8") == "old content"
    assert res["verification"]["ok"] is True and res["verification"]["checks"]


def test_agent_caches_ai_plan_and_applies_it_after_confirmation(tmp_path, monkeypatch):
    from ttlx_agent.agent import Agent
    from ttlx_agent import agent as agent_module
    from ttlx_agent.config import Config

    monkeypatch.setenv("TTLX_HOME", str(tmp_path))
    monkeypatch.setenv("TTLX_LEGACY_DIR", str(tmp_path / "_no_legacy"))
    folder = tmp_path / "answer"
    folder.mkdir()
    cfg = Config(tmp_path / "config.json")
    cfg.data["ai"]["api_key"] = "test-key"
    agent = Agent(config=cfg)
    record = parse_question(SAMPLE)
    record["tasks"] = record["tasks"][:2]  # this test returns steps 1 and 2
    record["answer_folder"] = str(folder)
    agent.questions.upsert(record)
    monkeypatch.setattr(agent_module.wlks_module, "get_schema_text", lambda config, rec: "")
    monkeypatch.setattr(agent_module.ai_module, "chat_completion", lambda *a, **k: (
        json.dumps({
            "markdown": "## 说明",
            "steps": [
                {"no": 1, "title": "执行", "sql": ["UPDATE t SET v=1"], "file": None, "content": None},
                {"no": 2, "title": "写文件", "sql": [], "file": "tj11.txt", "content": "SELECT 11;\n"},
            ],
        }, ensure_ascii=False),
        {"model": "mock", "latency_ms": 1},
    ))
    executed = []
    class Cursor:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def execute(self, sql): executed.append(sql)
    class Conn:
        def cursor(self): return Cursor()
        def close(self): pass
    monkeypatch.setattr(agent_module.wlks_module, "_connect", lambda config, rec: (Conn(), 3306))
    result = agent.wlks_ai_analyze(record["id"])
    assert result["apply_ready"] and result["plan_steps"] == 2
    with pytest.raises(Exception):
        agent.wlks_ai_apply(record["id"], confirm=False)
    out = agent.wlks_ai_apply(record["id"], confirm=True)
    assert out["ok"] and executed == ["UPDATE t SET v=1"]
    assert (folder / "tj11.txt").read_text(encoding="utf-8") == "SELECT 11;\n"


def test_agent_saves_mysql_answer_and_reuses_it_offline(tmp_path, monkeypatch):
    from ttlx_agent.agent import Agent
    from ttlx_agent import agent as agent_module
    from ttlx_agent.config import Config

    monkeypatch.setenv("TTLX_HOME", str(tmp_path))
    monkeypatch.setenv("TTLX_LEGACY_DIR", str(tmp_path / "_no_legacy"))
    cfg = Config(tmp_path / "config.json")
    cfg.data["ai"]["api_key"] = "test-key"
    agent = Agent(config=cfg)
    record = parse_question(TTLX_TITLE + TTLX_QUESTION, client="ttlx")
    agent.questions.upsert(record)
    steps = [
        {"no": i, "title": f"步骤{i}", "sql": [f"UPDATE t SET x={i}"], "file": None, "content": None}
        for i in range(1, 10)
    ]
    monkeypatch.setattr(agent_module.wlks_module, "get_schema_text", lambda config, rec: "")
    monkeypatch.setattr(agent_module.ai_module, "chat_completion", lambda *a, **k: (
        json.dumps({"markdown": "## 第 1 题 · 示例\n\n已保存的离线解析 `SQL`。", "steps": steps}, ensure_ascii=False),
        {"model": "mock-model", "latency_ms": 1234, "max_tokens": 16384},
    ))
    result = agent.wlks_ai_analyze(record["id"])
    assert result["apply_ready"] and result["answer_saved"] is True and result["saved_at"]
    saved = agent.questions.get(record["id"])
    answer = saved["mysql_answer"]
    assert answer["plan_ready"] is True and answer["truncated"] is False
    assert answer["markdown"].startswith("## 第 1 题") and len(answer["steps"]) == 9
    assert answer["model"] == "mock-model" and answer["latency_ms"] == 1234 and answer["generated_at"]
    assert agent.questions.stats()["mysql_answered"] == 1

    # Simulate a fresh app session with no API key.  The same question comes
    # back with a new answer-folder GUID, is merged into the stored record,
    # and must keep the saved AI answer/steps.
    cfg2 = Config(tmp_path / "config.json")
    assert cfg2.ai_ready() is False
    offline = Agent(config=cfg2)
    new_text = TTLX_TITLE.replace("QQ0000-0001", "QQ8888-8888") + TTLX_QUESTION
    monkeypatch.setattr(
        agent_module.wlks_module, "read_current_text",
        lambda config=None: {"client": "ttlx", "process": "TTStuentExam.exe", "text": new_text},
    )
    rec = offline.wlks_read_question()
    assert rec["id"] == record["id"] and rec["mysql_answer"]["plan_ready"] is True
    assert len(rec["mysql_answer"]["steps"]) == 9
    guide = offline.wlks_guide(rec["id"])
    assert guide["available"] is False and "应用题库答案" in guide["message"]

    # Even after losing the in-memory plan, apply must reuse the bank answer
    # without calling AI.
    offline._wlks_ai_plan = None
    executed: list[str] = []
    class Cursor:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def execute(self, sql): executed.append(sql)
    class Conn:
        def cursor(self): return Cursor()
        def close(self): pass
    monkeypatch.setattr(agent_module.wlks_module, "_connect", lambda config, rec: (Conn(), 3306))

    def ai_must_not_run(*args, **kwargs):
        raise AssertionError("saved MySQL answer must not call AI again")

    monkeypatch.setattr(agent_module.ai_module, "chat_completion", ai_must_not_run)
    out = offline.wlks_ai_apply(rec["id"], confirm=True)
    assert out["ok"] is True and out["from_bank"] is True
    assert executed == [f"UPDATE t SET x={i}" for i in range(1, 10)]


def test_invalid_ai_result_does_not_overwrite_saved_mysql_answer(tmp_path, monkeypatch):
    from ttlx_agent import wlks as wm

    store = QuestionStore(tmp_path / "questions.json")
    record = parse_question(TTLX_TITLE + TTLX_QUESTION, client="ttlx")
    store.upsert(record)
    saved = wm.save_ai_answer(
        store, record["id"], markdown="good old answer",
        steps=[{"no": 1, "title": "ok", "sql": ["UPDATE t SET x=1"], "file": None, "content": None}],
        model="mock", latency_ms=10,
    )
    before = store.get(record["id"])["mysql_answer"]
    assert before == saved["answer"]
    with pytest.raises(WlksError, match="未保存"):
        wm.save_ai_answer(store, record["id"], markdown="broken", steps=[], truncated=True)
    assert store.get(record["id"])["mysql_answer"] == before


def test_normalize_ai_plan_promotes_sql_files_and_replaces_divergent_sql():
    from ttlx_agent.wlks import normalize_ai_plan

    trigger = (
        "CREATE TRIGGER trg_demo AFTER INSERT ON t_demo FOR EACH ROW\n"
        "BEGIN\n  INSERT INTO t_audit (id) VALUES (NEW.id);\nEND;"
    )
    procedure = (
        "CREATE PROCEDURE proc_demo(IN x INT)\nBEGIN\n  SELECT x;\nEND;"
    )
    plan = normalize_ai_plan(json.dumps({
        "markdown": "解析",
        "steps": [
            {"no": 8, "title": "补全触发器", "sql": [], "file": "触发器.txt", "content": trigger},
            {"no": 9, "title": "补全存储过程",
             "sql": ["CREATE PROCEDURE proc_demo(IN x INT) BEGIN SELECT 123; END"],
             "file": "存储过程.txt", "content": procedure},
        ],
    }, ensure_ascii=False))
    by_no = {s["no"]: s for s in plan["steps"]}
    # A txt-only AI step is no longer allowed to skip the database object.
    assert by_no[8]["sql"] == [trigger] and by_no[8]["sql_from_file"] is True
    assert by_no[8]["kind"] == "sql_file"
    # The completed template is authoritative over a divergent AI SQL version.
    assert by_no[9]["sql"] == [procedure] and by_no[9]["sql_from_file"] is True
    assert len(by_no[9]["sql"]) == 1


def test_normalize_ai_plan_rejects_placeholders_or_file_only_non_sql():
    from ttlx_agent.wlks import normalize_ai_plan

    incomplete = {
        "markdown": "解析",
        "steps": [{
            "no": 8, "title": "触发器", "sql": [],
            "file": "触发器.txt",
            "content": "CREATE TRIGGER trg_demo AFTER INSERT ON t_demo FOR EACH ROW BEGIN SELECT 【    】; END;",
        }],
    }
    with pytest.raises(WlksError, match="未填写"):
        normalize_ai_plan(json.dumps(incomplete, ensure_ascii=False))
    file_only = {
        "markdown": "解析",
        "steps": [{"no": 8, "title": "只写文件", "sql": [], "file": "触发器.txt", "content": "just text, not sql"}],
    }
    with pytest.raises(WlksError, match="不会只写本地文件"):
        normalize_ai_plan(json.dumps(file_only, ensure_ascii=False))


def test_answer_file_templates_reads_top_level_small_answer_files(tmp_path):
    from ttlx_agent.wlks import answer_file_templates

    folder = tmp_path / "answer"
    folder.mkdir()
    (folder / "触发器.txt").write_text("CREATE TRIGGER x BEGIN SELECT 【    】; END;\n", encoding="utf-8")
    (folder / "tj11.sql").write_text("SELECT 1;\n", encoding="utf-8")
    (folder / "触发器.txt.bak-20261229-000000").write_text("old", encoding="utf-8")
    (folder / "too-big.txt").write_text("x" * (70 * 1024), encoding="utf-8")
    data = folder / "MYSQLDB"
    data.mkdir()
    (data / "internal.txt").write_text("must not enter the prompt", encoding="utf-8")
    items = answer_file_templates({"answer_folder": str(folder)})
    assert [item["name"] for item in items] == ["tj11.sql", "触发器.txt"]
    assert "【    】" in items[1]["content"] and "internal" not in str(items)


def test_apply_ai_plan_from_trigger_file_executes_sql_and_verifies_database_object(tmp_path, monkeypatch):
    from ttlx_agent import wlks as wm
    from ttlx_agent.questions import QuestionStore

    folder = tmp_path / "answer"
    folder.mkdir()
    record = parse_question(TTLX_TITLE + TTLX_QUESTION, client="ttlx")
    record["answer_folder"] = str(folder)
    store = QuestionStore(tmp_path / "questions.json")
    store.upsert(record)
    trigger = (
        "CREATE TRIGGER trg_demo AFTER INSERT ON t_demo FOR EACH ROW\n"
        "BEGIN\n  INSERT INTO t_audit (id) VALUES (NEW.id);\nEND;"
    )
    plan = wm.normalize_ai_plan(json.dumps({
        "markdown": "解析",
        "steps": [{
            "no": 8, "title": "补全触发器", "sql": [],
            "file": "触发器.txt", "content": trigger,
        }],
    }, ensure_ascii=False))
    executed: list[str] = []
    state: set[tuple[str, str]] = set()

    class Cursor:
        def __init__(self):
            self.last = None
            self.rowcount = 0

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, sql, args=None):
            s = str(sql).strip()
            self.last = None
            self.rowcount = 0
            if s == "SELECT DATABASE()":
                self.last = ("db_class",)
            elif "information_schema.TABLES" in s:
                self.last = None
            elif "information_schema.TRIGGERS" in s:
                if args and ("trigger", str(args[1])) in state:
                    self.last = ("AFTER", "INSERT", "t_demo")
            elif "information_schema.ROUTINES" in s:
                self.last = None
            else:
                executed.append(s)
                created = wm._created_object(s)
                if created is not None:
                    state.add((created[0], created[2]))
                self.rowcount = 1 if s.upper().startswith("INSERT") else 0

        def fetchone(self):
            return self.last

    conn = type("Conn", (), {
        "cursor": lambda self: Cursor(),
        "close": lambda self: setattr(self, "closed", True),
    })()
    monkeypatch.setattr(wm, "_connect", lambda config, rec: (conn, 3306))
    res = wm.apply_ai_plan(store, {}, record["id"], plan["steps"], confirm=True)
    assert res["ok"] is True, res
    assert executed == [trigger]
    assert res["results"][0]["sql_from_file"] is True
    assert res["results"][0]["sql_executed"] == 1
    assert res["verification"]["ok"] is True
    assert res["verification"]["db_objects"] == [{
        "step": 8, "kind": "trigger", "name": "trg_demo",
        "schema": "", "exists": True, "detail": "db_class.trg_demo · AFTER INSERT ON t_demo",
    }]
    assert any("TRIGGER trg_demo 已保存" in c["name"] and c["ok"] for c in res["verification"]["checks"])
    assert (folder / "触发器.txt").read_text(encoding="utf-8") == trigger
    assert conn.closed is True


def test_wlks_ai_prompt_includes_templates_and_rejects_missing_tasks(tmp_path, monkeypatch):
    from ttlx_agent.agent import Agent
    from ttlx_agent import agent as agent_module
    from ttlx_agent.config import Config

    monkeypatch.setenv("TTLX_HOME", str(tmp_path))
    monkeypatch.setenv("TTLX_LEGACY_DIR", str(tmp_path / "_no_legacy"))
    folder = tmp_path / "answer"
    folder.mkdir()
    template_text = "CREATE TRIGGER trg_demo AFTER INSERT ON t_demo FOR EACH ROW BEGIN SELECT 【    】; END;"
    (folder / "触发器.txt").write_text(template_text, encoding="utf-8")
    cfg = Config(tmp_path / "config.json")
    cfg.data["ai"]["api_key"] = "test-key"
    agent = Agent(config=cfg)
    record = parse_question(TTLX_TITLE + TTLX_QUESTION, client="ttlx")
    record["answer_folder"] = str(folder)
    agent.questions.upsert(record)
    captured = {}

    def fake_chat(messages, settings, *, max_tokens=900):
        captured["messages"] = messages
        return json.dumps({"markdown": "partial", "steps": [
            {"no": 1, "title": "只做一题", "sql": ["UPDATE t SET x=1"], "file": None, "content": None},
        ]}, ensure_ascii=False), {"model": "mock", "latency_ms": 1, "truncated": False}

    monkeypatch.setattr(agent_module.ai_module, "chat_completion", fake_chat)
    monkeypatch.setattr(agent_module.wlks_module, "get_schema_text", lambda config, rec: "")
    result = agent.wlks_ai_analyze(record["id"])
    prompt = captured["messages"][1]["content"]
    assert "### 触发器.txt" in prompt and "【    】" in prompt
    assert "必须实际在当前练习数据库执行" in prompt and "只填本地 txt 不算完成" in prompt
    assert "ON UPDATE CURRENT_TIMESTAMP" in prompt and "平台标准答案" in prompt
    assert "COUNT(*)" in prompt and "不要用 COUNT(字段)" in prompt
    assert result["apply_ready"] is False
    assert "缺少第" in result["plan_error"] and "2" in result["plan_error"] and "9" in result["plan_error"]


def _mysql_config(database: str) -> dict:
    return {"host": "127.0.0.1", "user": "root", "password": "", "port": 6033, "fallback_port": 3306, "database": database}


def _server_available() -> bool:
    # This integration test deliberately uses the dedicated practice server
    # on 6033.  mysql_status(..., fallback_port=3306) can be True because the
    # live TTLX exercise server is running there; that server belongs to the
    # user's current exam and must not be used for temporary self-test DBs.
    try:
        import pymysql
        conn = pymysql.connect(host="127.0.0.1", port=6033, user="root", password="", connect_timeout=1)
        conn.close()
        return True
    except Exception:
        return False


@pytest.mark.skipif(not _server_available(), reason="practice MySQL server not available")
def test_apply_guide_on_temporary_mysql_database(tmp_path):
    import pymysql

    admin = pymysql.connect(host="127.0.0.1", port=6033, user="root", password="", autocommit=True, charset="utf8mb4")
    dbname = "ttlx_selftest_" + uuid.uuid4().hex[:8]
    folder = tmp_path / "answer"
    folder.mkdir()
    # Existing answer files must be backed up before being replaced.
    (folder / "tj11.txt").write_text("old tj11", encoding="utf-8")
    (folder / "trigger.txt").write_text("old trigger", encoding="utf-8")
    record = parse_question(SAMPLE)
    record["answer_folder"] = str(folder)
    record["database"] = dbname
    record["mysql"] = {"host": "127.0.0.1", "user": "root", "password": "", "ports": [6033]}
    try:
        with admin.cursor() as cur:
            cur.execute(f"CREATE DATABASE `{dbname}` CHARACTER SET utf8mb4")
            cur.execute(f"USE `{dbname}`")
            # Deliberately wrong t_admin like a learner's first attempt: id lacks AUTO_INCREMENT.
            cur.execute("CREATE TABLE t_admin (id INT(10) NOT NULL, username VARCHAR(20) DEFAULT NULL, password VARCHAR(20) DEFAULT NULL, PRIMARY KEY(id)) ENGINE=InnoDB DEFAULT CHARSET=utf8")
            cur.execute("CREATE TABLE t_driver (id INT(11) NOT NULL AUTO_INCREMENT, name VARCHAR(50), sex CHAR(2), age INT(3), salary DECIMAL(10,2), PRIMARY KEY(id)) ENGINE=InnoDB DEFAULT CHARSET=utf8")
            cur.execute("CREATE TABLE t_bus (id INT(10) NOT NULL AUTO_INCREMENT, platenum CHAR(20) NOT NULL, linenum CHAR(20) NOT NULL, PRIMARY KEY(id)) ENGINE=InnoDB DEFAULT CHARSET=utf8")
            cur.execute("CREATE TABLE t_attendance (id INT(10) NOT NULL AUTO_INCREMENT, b_id INT(10) NOT NULL, d_id INT(10) NOT NULL, starttime DATETIME DEFAULT NULL, PRIMARY KEY(id)) ENGINE=InnoDB DEFAULT CHARSET=utf8")
            cur.execute("INSERT INTO t_driver (id,name,sex,age,salary) VALUES (10001,'张三','男',30,5000),(10002,'李四','女',28,6000)")
            cur.execute("INSERT INTO t_bus (id,platenum,linenum) VALUES (10001,'鄂A00001','518'),(10019,'鄂A10019','518'),(10020,'鄂A10020','546')")
            cur.execute("INSERT INTO t_attendance (id,b_id,d_id,starttime) VALUES (10012,10001,10001,'2023-08-01 08:00:00'),(10013,10019,10002,'2023-08-01 09:30:00'),(10014,10020,10001,'2023-08-02 10:00:00')")
        store = QuestionStore(tmp_path / "questions.json")
        store.upsert(record)
        cfg = _mysql_config(dbname)
        with pytest.raises(WlksError):
            apply_guide(store, cfg, record["id"], confirm=False)
        res = apply_guide(store, cfg, record["id"], confirm=True)
        assert res["ok"] is True, res
        assert len(res["results"]) == 9 and all(r["ok"] for r in res["results"])
        assert res["verification"]["ok"] is True
        assert any(c["name"].startswith("9b.") and c["ok"] for c in res["verification"]["checks"])
        # Backups contain the previous content.
        backups = {Path(b["backup"]).name.split(".bak-")[0]: Path(b["backup"]).read_text(encoding="utf-8") for b in res["backups"]}
        assert backups["tj11.txt"] == "old tj11" and backups["trigger.txt"] == "old trigger"
        # Answer files were written and contain no placeholders.
        assert "GROUP BY linenum" in (folder / "tj11.txt").read_text(encoding="utf-8")
        assert "DATE(a.starttime) = '2023-08-01'" in (folder / "tj12.txt").read_text(encoding="utf-8")
        for name in ("trigger.txt", "procedure.txt"):
            txt = (folder / name).read_text(encoding="utf-8")
            assert "【？】" not in txt and "INSERT INTO t_driver_audit" in txt if name == "trigger.txt" else "【？】" not in txt and "INTO driver_name" in txt
        # Query the temporary DB and verify the stored objects + data.
        with admin.cursor() as cur:
            cur.execute(f"USE `{dbname}`")
            cur.execute("SELECT EXTRA FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=%s AND TABLE_NAME='t_admin' AND COLUMN_NAME='id'", (dbname,))
            assert "auto_increment" in cur.fetchone()[0].lower()
            cur.execute("SELECT COUNT(*) FROM t_attendance WHERE id=10012")
            assert cur.fetchone()[0] == 0
            cur.execute("SELECT driver_name FROM (SELECT @x:=0) init") if False else None
            cur.execute("CALL pro_GetDriverName('鄂A10019', @dn)")
            cur.execute("SELECT @dn")
            assert cur.fetchone()[0] == "李四"
            # Trigger smoke test: deleting a temporary driver should be audited.
            cur.execute("INSERT INTO t_driver (id,name,sex,age,salary) VALUES (19999,'待删除','男',20,1000)")
            cur.execute("DELETE FROM t_driver WHERE id=19999")
            cur.execute("SELECT d_id FROM t_driver_audit WHERE d_id=19999")
            assert cur.fetchone()[0] == 19999
    finally:
        try:
            with admin.cursor() as cur:
                cur.execute(f"DROP DATABASE IF EXISTS `{dbname}`")
        finally:
            admin.close()

def test_wlks_solve_modes_use_bank_without_ai_and_report_status(tmp_path, monkeypatch):
    from ttlx_agent.agent import Agent
    from ttlx_agent import agent as agent_module
    from ttlx_agent.config import Config
    from ttlx_agent import wlks as wm

    monkeypatch.setenv("TTLX_HOME", str(tmp_path))
    monkeypatch.setenv("TTLX_LEGACY_DIR", str(tmp_path / "_no_legacy"))
    cfg = Config(tmp_path / "config.json")
    cfg.data["ai"]["api_key"] = "test-key"
    agent = Agent(config=cfg)
    record = parse_question(TTLX_TITLE + TTLX_QUESTION, client="ttlx")
    agent.questions.upsert(record)

    # bank_only without a saved answer never calls AI
    def ai_must_not_run(*a, **k):
        raise AssertionError("bank_only must not call AI")

    monkeypatch.setattr(agent_module.ai_module, "chat_completion", ai_must_not_run)
    miss = agent.wlks_solve(record["id"], "bank_only")
    assert miss["ok"] is True and miss["apply_ready"] is False and miss["steps"] == []
    assert "未调用 AI" in miss["markdown"]

    # Save an answer, then bank_first returns it offline with full steps
    steps = [{"no": 1, "title": "更新", "sql": ["UPDATE t SET x=1"], "file": None, "content": None}]
    wm.save_ai_answer(agent.questions, record["id"], markdown="## 解析", steps=steps, model="mock")
    hit = agent.wlks_solve(record["id"], "bank_first")
    assert hit["apply_ready"] is True and hit["from_bank"] is True
    assert hit["steps"] == steps and hit["plan_steps"] == 1

    # status reports both clients separately
    monkeypatch.setattr(wm, "find_mysql_clients", lambda config=None: [
        {"pid": 111, "name": "TTStuentExam.exe", "kind": "ttlx"},
        {"pid": 222, "name": "K_CLIENT.EXE", "kind": "wlks"},
    ])
    st = agent.status()
    assert st["clients"]["ttlx_running"] is True and st["clients"]["ttlx_pid"] == 111
    assert st["clients"]["wlks_running"] is True and st["clients"]["wlks_pid"] == 222
    monkeypatch.setattr(wm, "find_mysql_clients", lambda config=None: [
        {"pid": 333, "name": "TTStuentExam.exe", "kind": "ttlx"},
    ])
    st = agent.status()
    assert st["clients"]["ttlx_running"] is True and st["clients"]["wlks_running"] is False


def test_wlks_guide_no_longer_offers_builtin_guide(tmp_path, monkeypatch):
    from ttlx_agent.agent import Agent
    from ttlx_agent.config import Config

    monkeypatch.setenv("TTLX_HOME", str(tmp_path))
    monkeypatch.setenv("TTLX_LEGACY_DIR", str(tmp_path / "_no_legacy"))
    agent = Agent(config=Config(tmp_path / "config.json"))
    record = parse_question(SAMPLE)
    agent.questions.upsert(record)
    guide = agent.wlks_guide(record["id"])
    assert guide["available"] is False
    assert "仅解题" in guide["message"]


def test_wlks_verify_and_report_read_back_files_and_objects(tmp_path, monkeypatch):
    from ttlx_agent.agent import Agent
    from ttlx_agent import agent as agent_module
    from ttlx_agent.config import Config
    from ttlx_agent import wlks as wm

    monkeypatch.setenv("TTLX_HOME", str(tmp_path))
    monkeypatch.setenv("TTLX_LEGACY_DIR", str(tmp_path / "_no_legacy"))
    folder = tmp_path / "answer"
    folder.mkdir()
    (folder / "tj11.txt").write_text("SELECT 11;\n", encoding="utf-8")
    cfg = Config(tmp_path / "config.json")
    agent = Agent(config=cfg)
    record = parse_question(SAMPLE)
    record["answer_folder"] = str(folder)
    agent.questions.upsert(record)
    steps = [
        {"no": 1, "title": "写文件", "sql": [], "file": "tj11.txt", "content": "SELECT 11;\n"},
        {"no": 2, "title": "建视图", "sql": ["CREATE VIEW v_demo AS SELECT 1"], "file": None, "content": None},
    ]
    agent._wlks_ai_plan = {"question_id": record["id"], "steps": steps}

    class Cursor:
        def __init__(self): self.last = ""
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def execute(self, sql, params=None): self.last = sql
        def fetchone(self):
            if "SELECT DATABASE()" in self.last:
                return ("db_bus",)
            if "information_schema.TABLES" in self.last:
                return ("VIEW",)
            return None
    class Conn:
        def cursor(self): return Cursor()
        def close(self): pass
    monkeypatch.setattr(agent_module.wlks_module, "_connect", lambda config, rec: (Conn(), 3306))
    v = agent.wlks_verify(record["id"], apply_result={"results": [{"no": 2, "ok": True, "rowcount": 0}]})
    assert v["ok"] is True and any("v_demo" in c["name"] for c in v["checks"])
    assert any("tj11.txt" in c["name"] and c["ok"] for c in v["checks"])

    rep = agent.wlks_report(record["id"], verification=v)
    assert rep["ok"] is True and Path(rep["path"]).is_file()
    text = Path(rep["path"]).read_text(encoding="utf-8")
    assert "MySQL 实操练习报告" in text and "tj11.txt" in text and "回读校验明细" in text
    # Report saved under runs/, never inside data/
    assert "runs" in Path(rep["path"]).parts
