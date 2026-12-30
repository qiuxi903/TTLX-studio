"""SQLite storage layer tests: migration fidelity, CRUD, backups, search."""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

import pytest

from ttlx_agent.bank import Bank, load_bank_data
from ttlx_agent.questions import QuestionStore
from ttlx_agent.storage import Database, create_backup, list_backups, migrate_legacy_json, restore_backup

OPTIONS = ["A. 甲选项", "B. 乙选项", "C. 丙选项", "D. 丁选项"]


def _question(i: int, *, kind: str = "choice", origin: str | None = None) -> dict:
    stem = f"合成存储测试题目 {i}：关于数据库索引与事务隔离级别的说法哪项正确？"
    q = {
        "id": f"choice-test-{i}", "kind": kind, "type_label": "单选", "title": stem, "stem": stem,
        "stem_key": f"stemkey-{i}", "options": list(OPTIONS), "answer": "B", "pick": "乙选项",
        "explanation": f"解析 {i}：乙选项正确。", "mnemonic": f"口诀 {i}",
        "sources": ["合成试卷"], "source_ids": ["p1"], "tags": [],
    }
    if origin:
        q["origin"] = origin
        q["model"] = "mock-model"
        q["confidence"] = 0.9
    return q


def _mysql(i: int = 1) -> dict:
    return {
        "id": f"wlks-mysql-test-{i}", "kind": "mysql_practical", "type_label": "MySQL 实操",
        "title": f"MySQL 合成题 {i}", "stem": "MySQL 合成题干", "stem_key": "",
        "database": "db_test", "answer_folder": r"C:\Exam\T1", "collected_at": "2026-12-30T10:00:00",
        "tasks": [{"no": 1, "text": "创建表 t_demo"}, {"no": 2, "text": "写入文件 tj11.txt"}],
        "sources": ["TTLX · 学生端"], "source_ids": ["TTLX"], "tags": [],
        "guide_available": False,
        "mysql_answer": {
            "version": 1, "markdown": "## 解析", "steps": [{"no": 1, "title": "建表", "sql": ["CREATE TABLE t_demo(id INT)"], "file": None, "content": None}],
            "model": "mock", "latency_ms": 12, "max_tokens": 100, "generated_at": "2026-12-30T10:00:00",
            "plan_ready": True, "truncated": False, "plan_error": "",
        },
    }


def _write_legacy(data: Path) -> dict:
    data.mkdir(parents=True, exist_ok=True)
    items = [_mysql(1), _question(1, origin="ai"), _question(2), _question(3, origin="ai")]
    (data / "questions.json").write_text(json.dumps({"version": 1, "updated_at": "2026-12-30T00:00:00", "items": items}, ensure_ascii=False, indent=1), encoding="utf-8")
    bank = {
        "version": 1, "built_at": "2026-12-30T00:00:00", "source": "synthetic",
        "stats": {"papers": 1, "question_papers": 1, "questions": 2, "unique_stems": 2, "explained": 1, "conflicts": 0},
        "papers": [{"id": "p1", "title": "合成试卷", "kind": "practice", "count": 2,
                    "questions": [{"q": 1, "stem": "合成题一", "stem_key": "k1", "options": OPTIONS, "answer": "B", "pick": "乙选项", "explanation": "解析", "mnemonic": ""}]}],
        "index": {"k1": {"paper_id": "p1", "q": 1, "answer": "B", "pick": "乙选项", "explanation": "解析", "mnemonic": "", "stem": "合成题一"}},
        "conflicts": [],
    }
    (data / "bank.json").write_text(json.dumps(bank, ensure_ascii=False), encoding="utf-8")
    # One cache entry with stem/options (mergeable) and one legacy entry without (leftover).
    cache = {
        "stemkey-1": {"answer": "B", "pick": "乙选项", "explanation": "缓存解析", "mnemonic": "", "stem": "缓存题目一", "options": OPTIONS, "model": "mock", "solved_at": "2026-12-30T00:00:00"},
        "legacykey": {"answer": "C", "pick": "丙选项", "explanation": "旧缓存无题干"},
    }
    (data / "ai_cache.json").write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    return {"questions": items, "bank": bank, "cache": cache}


def test_migration_is_lossless_verified_and_idempotent(tmp_path):
    legacy = _write_legacy(tmp_path)
    db = Database(tmp_path / "ttlx.db")
    report = migrate_legacy_json(db, tmp_path)
    assert report["migrated"] is True and report["verified"] is True
    # 4 legacy questions + 1 cache-only question folded in from ai_cache.json
    assert report["imported"]["questions"] == 5 and report["imported"]["mysql_practical"] == 1
    assert report["imported"]["cache_leftover"] == 1
    # Legacy files are backed up and left untouched.
    backup = Path(report["backup"])
    assert backup.is_dir() and (backup / "questions.json").is_file()
    for name in ("questions.json", "bank.json", "ai_cache.json"):
        assert (tmp_path / name).is_file()
    # Every field of every migrated question survives unchanged.
    store = QuestionStore(db=db)
    by_id = {q["id"]: q for q in store.items}
    for original in legacy["questions"]:
        migrated = by_id[original["id"]]
        for key, value in original.items():
            assert migrated.get(key) == value, (original["id"], key)
    # Bank tables round-trip exactly.
    bank = load_bank_data(db)
    assert bank["index"] == legacy["bank"]["index"] and bank["papers"] == legacy["bank"]["papers"]
    # Second run does nothing.
    again = migrate_legacy_json(db, tmp_path)
    assert again["migrated"] is False and again.get("already_migrated") is True
    assert store.stats()["total"] == 5


def test_migration_rolls_back_on_corrupt_json_and_keeps_original(tmp_path):
    _write_legacy(tmp_path)
    (tmp_path / "questions.json").write_text("{ this is not json", encoding="utf-8")
    db = Database(tmp_path / "ttlx.db")
    report = migrate_legacy_json(db, tmp_path)
    # Unparseable questions.json is reported and imported as empty; the
    # corrupt original is never deleted or overwritten.
    assert "questions_error" in report
    assert (tmp_path / "questions.json").read_text(encoding="utf-8") == "{ this is not json"
    assert db.get_meta("legacy_json_migrated")


def test_crud_edit_delete_bulk_and_stats(tmp_path):
    store = QuestionStore(tmp_path / "ttlx.db")
    store.import_items([_mysql(1), _question(1, origin="ai"), _question(2)])
    assert store.stats() == {"total": 3, "choice": 2, "mysql_practical": 1, "mysql_answered": 1, "explained": 2, "unique_stems": 2, "ai_learned": 1}
    # Edit a choice question: change answer letter -> pick re-derived, id stable.
    updated = store.update_question("choice-test-1", {"answer": "C", "explanation": "人工修订解析", "mnemonic": "新口诀"})
    assert updated["answer"] == "C" and updated["pick"] == "丙选项"
    assert updated["explanation"] == "人工修订解析" and updated["edited_at"]
    assert store.get("choice-test-1")["id"] == "choice-test-1"
    # Invalid answer is rejected without touching data.
    with pytest.raises(ValueError):
        store.update_question("choice-test-1", {"answer": "Z"})
    assert store.get("choice-test-1")["answer"] == "C"
    # Edit MySQL tasks.
    m = store.update_question("wlks-mysql-test-1", {"title": "改过的 MySQL 题", "tasks": [{"no": 1, "text": "新任务一"}]})
    assert m["title"] == "改过的 MySQL 题" and m["tasks"] == [{"no": 1, "text": "新任务一"}]
    # Delete one + bulk delete.
    assert store.delete("choice-test-2") is True and store.delete("choice-test-2") is False
    assert store.delete_many(["wlks-mysql-test-1", "missing-id"]) == 1
    assert store.stats()["total"] == 1


def test_search_filter_and_paging(tmp_path):
    store = QuestionStore(tmp_path / "ttlx.db")
    items = [_question(i) for i in range(1, 13)]
    items.append(_mysql(1))
    store.import_items(items)
    all_res = store.search("", kind="all", page=1, page_size=5)
    assert all_res["total"] == 13 and all_res["pages"] == 3 and len(all_res["items"]) == 5
    page3 = store.search("", kind="all", page=3, page_size=5)
    assert len(page3["items"]) == 3
    # Chinese 2-character query works (LIKE on precomputed search_text).
    hit = store.search("索引", kind="choice")
    assert hit["total"] == 12 and hit["items"][0]["kind"] == "choice"
    # Wildcards are matched literally.
    assert store.search("%", kind="all")["total"] == 0
    assert store.search("MySQL", kind="mysql")["total"] == 1
    explained = store.search("", kind="explained")
    assert explained["total"] == 13  # 12 choice explanations + 1 MySQL with saved plan
    # Editing updates search_text immediately.
    store.update_question("choice-test-1", {"explanation": "独特关键词甲乙丙"})
    assert store.search("独特关键词", kind="choice")["total"] == 1
    # Deleting removes it from search.
    store.delete("choice-test-1")
    assert store.search("独特关键词", kind="choice")["total"] == 0


def test_ai_cache_merge_adds_missing_question_and_keeps_unattached(tmp_path):
    _write_legacy(tmp_path)
    db = Database(tmp_path / "ttlx.db")
    migrate_legacy_json(db, tmp_path)
    store = QuestionStore(db=db)
    # The cache entry with stem/options that had no matching question was
    # folded into questions as a learned choice record.
    assert store.stats()["ai_learned"] == 3
    assert any(q.get("stem") == "缓存题目一" for q in store.items)
    # The legacy entry without stem/options stays in the ai_cache table.
    with db.read() as conn:
        rows = [r["cache_key"] for r in conn.execute("SELECT cache_key FROM ai_cache")]
    assert rows == ["legacykey"]


def test_backup_restore_round_trip(tmp_path):
    store = QuestionStore(tmp_path / "ttlx.db")
    store.import_items([_question(1), _question(2)])
    backup = create_backup(store.db, "test")
    assert backup.is_file() and backup.parent == tmp_path / "backups"
    assert len(list_backups(store.db)) == 1
    store.delete("choice-test-1")
    store.update_question("choice-test-2", {"explanation": "改坏了"})
    assert store.stats()["total"] == 1
    res = restore_backup(store.db, backup)
    assert res["ok"] is True and Path(res["safety_backup"]).is_file()
    fresh = QuestionStore(tmp_path / "ttlx.db")
    assert fresh.stats()["total"] == 2
    assert fresh.get("choice-test-2")["explanation"] == "解析 2：乙选项正确。"
    # Corrupt backup is rejected.
    bad = tmp_path / "bad.db"
    bad.write_bytes(b"not a sqlite database")
    with pytest.raises(Exception):
        restore_backup(store.db, bad)


def test_20k_questions_insert_search_update_delete_are_fast(tmp_path):
    store = QuestionStore(tmp_path / "ttlx.db")
    items = [_question(i) for i in range(20000)]
    t0 = time.time()
    store.import_items(items)
    t_insert = time.time() - t0
    t0 = time.time()
    res = store.search("索引", kind="choice", page=1, page_size=50)
    t_search = time.time() - t0
    t0 = time.time()
    store.update_question("choice-test-12345", {"explanation": "改"})
    t_update = time.time() - t0
    t0 = time.time()
    store.delete("choice-test-12345")
    t_delete = time.time() - t0
    assert res["total"] == 20000 and len(res["items"]) == 50
    assert store.stats()["total"] == 19999
    # Generous bounds: the old whole-file JSON rewrite would be far slower.
    assert t_insert < 15.0, t_insert
    assert t_search < 2.0, t_search
    assert t_update < 0.5 and t_delete < 0.5, (t_update, t_delete)


def test_ai_cache_does_not_reimport_legacy_json_after_migration(tmp_path, monkeypatch):
    """AICache must not duplicate cache entries that migration already merged."""
    from ttlx_agent.ai import AICache
    _write_legacy(tmp_path)
    monkeypatch.setenv("TTLX_DATA_DIR", str(tmp_path))
    db = Database(tmp_path / "ttlx.db")
    report = migrate_legacy_json(db, tmp_path)
    assert report["imported"]["cache_leftover"] == 1
    before = db.connect().execute("SELECT COUNT(*) FROM ai_cache").fetchone()[0]
    cache = AICache(tmp_path / "ai_cache.json")
    after = cache.db.connect().execute("SELECT COUNT(*) FROM ai_cache").fetchone()[0]
    assert before == 1 and after == 1
    assert list(cache.data.keys()) == ["legacykey"]
