"""AI answers become durable, visible, reusable question-bank entries."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ttlx_agent.agent import Agent
from ttlx_agent.ai import AIError
from ttlx_agent.config import Config
from ttlx_agent.normalize import stem_key
from ttlx_agent.questions import AI_SOURCE_LABEL, QuestionStore

STEM = "这是一道只存在于本次练习中的全新选择题，请选择正确选项。"
OPTIONS = ["A. 甲选项", "B. 乙选项", "C. 丙选项", "D. 丁选项"]


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("TTLX_HOME", str(tmp_path))
    monkeypatch.setenv("TTLX_LEGACY_DIR", str(tmp_path / "_no_legacy"))
    return tmp_path


def _config(tmp_path):
    cfg = Config(tmp_path / "config.json")
    cfg.data["ai"]["api_key"] = "test-key"
    cfg.data["ai"]["max_retries"] = 0
    cfg.data["ai"]["timeout"] = 2
    return cfg


class ScanBackend:
    def __init__(self, items):
        self.items = items

    def scan(self, total=None, progress_cb=None, cancel_event=None):
        return [dict(x) for x in self.items]


def test_ai_answer_is_saved_to_visible_bank_reused_without_cache_or_ai_and_survives_rebuild(env, monkeypatch):
    tmp_path = env
    calls = []

    def fake_chat(messages, settings, *, max_tokens=900):
        calls.append(settings.get("model"))
        content = json.dumps(
            {"answer": "B", "explanation": "乙选项符合题意。", "mnemonic": "新题选乙", "confidence": 0.92},
            ensure_ascii=False,
        )
        return content, {"model": "mock-reasoner", "latency_ms": 321}

    monkeypatch.setattr("ttlx_agent.ai.chat_completion", fake_chat)
    events = []
    scan = [{"q": 1, "text": STEM, "options": OPTIONS, "settled": True}]
    agent = Agent(config=_config(tmp_path), backend=ScanBackend(scan), emit=lambda e, p: events.append((e, p)))
    agent.scan(total=1)
    result = agent.solve()

    assert result["stats"] == {"total": 1, "bank": 0, "ai": 1, "unsolved": 0}
    assert result["questions_added"] == 1 and result["questions_updated"] == 0 and result["questions_total"] == 1
    assert any(name == "questions_updated" for name, _ in events)
    assert calls == ["deepseek-chat"]  # one real AI call, using the configured model setting

    data = tmp_path / "data"
    store = QuestionStore(data / "questions.json")
    stats = store.stats()
    assert stats["total"] == 1 and stats["choice"] == 1 and stats["ai_learned"] == 1
    entry = next(q for q in store.items if q.get("origin") == "ai")
    assert entry["stem"] == STEM and entry["title"] == STEM
    assert entry["stem_key"] == stem_key(STEM)
    assert entry["options"] == OPTIONS
    assert entry["answer"] == "B" and entry["pick"] == "乙选项"
    assert entry["explanation"] == "乙选项符合题意。" and entry["mnemonic"] == "新题选乙"
    assert entry["model"] == "mock-reasoner" and entry["confidence"] == 0.92
    assert entry["sources"] == [AI_SOURCE_LABEL] and entry["tags"] == ["AI 补充"]
    assert entry["first_learned_at"] and entry["learned_at"]

    # v1.5.0: durable data lives in SQLite; the AI cache no longer writes a
    # separate JSON file (cache entries are merged into the question bank).
    assert (data / "ttlx.db").is_file()
    assert not (data / "questions.json").exists() and not (data / "ai_cache.json").exists()
    assert store.get(entry["id"])["origin"] == "ai"

    # Rebuilding the historical bank must not erase locally learned questions.
    agent.rebuild_bank()
    after_rebuild = QuestionStore(data / "questions.json")
    assert after_rebuild.stats()["total"] == 1 and after_rebuild.stats()["ai_learned"] == 1
    assert after_rebuild.get(entry["id"])["explanation"] == "乙选项符合题意。"

    # A fresh process, no separate cache at all, shuffled options, offline bank-only:
    # the learned entry itself is now a local answer source.
    shuffled = ["A. 丁选项", "B. 甲选项", "C. 乙选项", "D. 丙选项"]
    scan2 = [{"q": 1, "text": STEM.replace("（", "(").replace("，", "， "), "options": shuffled, "settled": True}]
    agent2 = Agent(config=_config(tmp_path), backend=ScanBackend(scan2))
    agent2.scan(total=1)
    result2 = agent2.solve(mode="bank_only")
    assert result2["stats"] == {"total": 1, "bank": 0, "ai": 1, "unsolved": 0}
    assert result2["questions_added"] == 0
    doc = json.loads(Path(result2["answers_file"]).read_text(encoding="utf-8"))
    item = doc["items"][0]
    assert item["source"] == "ai-cache" and item["match"] == "learned-exact"
    assert item["answer"] == "C" and item["pick"] == "乙选项" and item["model"] == "mock-reasoner"
    assert len(calls) == 1  # no second API request
    assert not (data / "ai_cache.json").exists()
    assert QuestionStore(data / "ttlx.db").stats()["total"] == 1


def test_old_ai_cache_is_backfilled_from_run_artifact_once_and_persisted(env):
    tmp_path = env
    data = tmp_path / "data"
    data.mkdir(parents=True)
    run = tmp_path / "runs" / "20260101-000000"
    run.mkdir(parents=True)
    rec = {
        "answer": "B",
        "pick": "乙选项",
        "explanation": "旧缓存里的解析。",
        "mnemonic": "旧口诀",
        "source": "ai",
        "model": "mock-old-model",
        "confidence": 0.9,
        "solved_at": "2026-01-01T00:00:00",
        "latency_ms": 1500,
    }
    # Simulate the previous on-disk format: cache record has no stem/options.
    (data / "ai_cache.json").write_text(json.dumps({stem_key(STEM): rec}, ensure_ascii=False), encoding="utf-8")
    artifact = {
        "items": [
            {"q": 1, "stem": STEM, "options": OPTIONS, "answer": "B", "pick": "乙选项", "source": "ai", "model": "mock-old-model"}
        ]
    }
    (run / "answers.json").write_text(json.dumps(artifact, ensure_ascii=False), encoding="utf-8")

    first = Agent(config=_config(tmp_path))
    assert first.ai_backfill["added"] == 1
    store = QuestionStore(data / "ttlx.db")
    assert store.stats()["total"] == 1 and store.stats()["ai_learned"] == 1
    entry = store.lookup_choice(STEM, OPTIONS)
    assert entry and entry["pick"] == "乙选项" and entry["model"] == "mock-old-model"
    assert entry["first_learned_at"]
    # v1.5.0: the legacy ai_cache.json was migrated into SQLite and left intact
    # as a read-only archive; the learned question now lives in ttlx.db.
    assert (data / "ai_cache.json").is_file()
    assert first.migration.get("migrated") is True

    # Restart: reconcile is idempotent, no duplicate rows, original timestamp kept.
    second = Agent(config=_config(tmp_path))
    assert second.ai_backfill["added"] == 0 and second.ai_backfill.get("unchanged") == 1
    again = QuestionStore(data / "ttlx.db")
    assert again.stats()["total"] == 1 and again.stats()["ai_learned"] == 1
    assert again.get(entry["id"])["first_learned_at"] == entry["first_learned_at"]
    # The durable answer survives even when run artifacts are removed.
    import shutil
    shutil.rmtree(tmp_path / "runs", ignore_errors=True)
    restored = Agent(config=_config(tmp_path))
    assert restored.ai_backfill["added"] == 0
    assert QuestionStore(data / "ttlx.db").lookup_choice(STEM, OPTIONS)["pick"] == "乙选项"


def test_record_ai_choice_is_deduplicated_and_refreshes_explanation(tmp_path):
    store = QuestionStore(tmp_path / "questions.json")
    rec = {"answer": "B", "pick": "乙选项", "explanation": "第一版", "mnemonic": "", "model": "m1", "confidence": 0.8}
    entry1, action1 = store.record_ai_choice(STEM, OPTIONS, rec)
    assert action1 == "added" and store.stats()["ai_learned"] == 1
    entry2, action2 = store.record_ai_choice(STEM, OPTIONS, rec)
    assert action2 == "unchanged" and entry2["id"] == entry1["id"] and store.stats()["total"] == 1
    changed = {**rec, "explanation": "第二版更完整", "mnemonic": "新口诀", "model": "m2", "confidence": 0.95}
    entry3, action3 = store.record_ai_choice(STEM, OPTIONS, changed)
    assert action3 == "updated" and entry3["id"] == entry1["id"]
    assert entry3["explanation"] == "第二版更完整" and entry3["mnemonic"] == "新口诀"
    assert entry3["first_learned_at"] == entry1["first_learned_at"]
    assert store.stats()["total"] == 1 and store.stats()["ai_learned"] == 1
    # Same stem with a different correct option is kept as a distinct variant.
    variant = {**rec, "answer": "C", "pick": "丙选项"}
    entry4, action4 = store.record_ai_choice(STEM, OPTIONS, variant)
    assert action4 == "added" and entry4["id"] != entry1["id"] and store.stats()["ai_learned"] == 2


def test_invalid_or_failed_ai_answers_never_enter_bank(env, monkeypatch):
    tmp_path = env
    with pytest.raises(ValueError):
        QuestionStore(tmp_path / "q.json").record_ai_choice(STEM, OPTIONS, {"answer": "B", "pick": "不存在的选项"})

    def fail(*args, **kwargs):
        raise AIError("模拟接口失败", fatal=False)

    monkeypatch.setattr("ttlx_agent.ai.chat_completion", fail)
    scan = [{"q": 1, "text": STEM, "options": OPTIONS, "settled": True}]
    agent = Agent(config=_config(tmp_path), backend=ScanBackend(scan))
    agent.scan(total=1)
    result = agent.solve()
    assert result["stats"]["ai"] == 0 and result["stats"]["unsolved"] == 1
    assert result["questions_added"] == 0
    assert agent.questions.stats()["ai_learned"] == 0
