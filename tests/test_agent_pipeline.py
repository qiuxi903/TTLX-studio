import json
import threading
from pathlib import Path

import pytest

from ttlx_agent.agent import Agent
from ttlx_agent.ai import AIError
from ttlx_agent.automation import ReviewPageError
from ttlx_agent.config import Config
from ttlx_agent.normalize import option_body, stem_key
from ttlx_agent.saved_answers import SavedRecord

SYNTHETIC_COUNT = 5


def _make_bank():
    """Build a small self-contained bank; no real exam content is shipped."""
    questions = []
    index = {}
    letters = "ABCD"
    for i in range(1, SYNTHETIC_COUNT + 1):
        options = ["A. 甲选项", "B. 乙选项", "C. 丙选项", "D. 丁选项"]
        answer = letters[(i - 1) % 4]
        pick = option_body(options[ord(answer) - 65])
        stem = f"合成题库题目{i}：请选择正确答案。"
        key = stem_key(stem)
        q = {
            "q": i, "stem": stem, "stem_key": key, "options": options,
            "answer": answer, "pick": pick,
            "explanation": f"这是合成题库题目{i}的解析。",
            "mnemonic": f"合成口诀{i}",
        }
        questions.append(q)
        index[key] = {
            "paper_id": "demo", "q": i, "answer": answer, "pick": pick,
            "explanation": q["explanation"], "mnemonic": q["mnemonic"], "stem": stem,
        }
    paper = {
        "id": "demo", "title": "合成题库", "date": "", "subject": "测试",
        "kind": "practice", "count": len(questions), "sources": ["synthetic"],
        "questions": questions,
    }
    return {
        "version": 1, "built_at": "2026-01-01T00:00:00", "source": "synthetic",
        "stats": {
            "papers": 1, "question_papers": 1, "questions": len(questions),
            "unique_stems": len(index), "explained": len(questions), "conflicts": 0,
        },
        "papers": [paper], "index": index, "conflicts": [],
    }


class FakeBackend:
    def __init__(self, scan, tmp_path, *, already_selected=False):
        self.items = scan
        self.dir = tmp_path / "paper-demo"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.saved = {}
        self.already_selected = already_selected
        self.answer_calls = 0
        self.status_calls = 0

    def status(self):
        self.status_calls += 1
        return {"running": False, "installed": True, "answer_root": str(self.dir.parent), "paper_dirs": [], "latest_paper": None}

    def scan(self, total=70, progress_cb=None, cancel_event=None):
        out = []
        for it in self.items:
            out.append(dict(it))
            if progress_cb:
                progress_cb({"q": it["q"], "total": total, "status": "OK", "text": it["text"][:30], "options_count": len(it["options"]), "options": it["options"]})
        return out

    def answer(self, scan, answers, *, paper_dir=None, progress_cb=None, cancel_event=None, allow_partial=False, **kw):
        self.answer_calls += 1
        entries = []
        seq = 0
        for it in scan:
            q = int(it["q"])
            if not it.get("options") or len(it["options"]) < 4:
                continue
            seq += 1
            letter = answers[str(q)]
            idx = ord(letter) - 65
            opt = it["options"][idx]
            fname = ""
            if not self.already_selected:
                fname = f"answer-{q}.bin"
                self.saved[fname] = SavedRecord(name=fname, answer=letter, ticks=seq)
                (self.dir / fname).write_bytes(b"fake")
            entries.append({"seq": seq, "status": "CLICKED", "q": q, "letter": letter, "option": opt, "pick": option_body(opt), "stem": it["text"], "file": fname, "changed": [fname] if fname else [], "no_write": not fname})
            if progress_cb:
                progress_cb({"phase": "answer", "event": "clicked", "seq": seq, "q": q, "letter": letter, "option": opt, "file": fname, "no_write": not fname, "handled": seq, "total": len(scan)})
        return {"paper_dir": str(self.dir), "entries": entries, "mapped": seq, "handled": seq, "clicked": seq, "no_write": 0 if not self.already_selected else seq, "failed": 0, "cancelled": False, "completed": True}

    def read_saved(self, paper_dir):
        return dict(self.saved)


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("TTLX_HOME", str(tmp_path))
    monkeypatch.setenv("TTLX_LEGACY_DIR", str(tmp_path / "_no_legacy"))
    data = tmp_path / "data"
    data.mkdir(parents=True, exist_ok=True)
    (data / "bank.json").write_text(json.dumps(_make_bank(), ensure_ascii=False), encoding="utf-8")
    return tmp_path


def _paper_questions(n=3, shuffle=False):
    p = _make_bank()["papers"][0]
    out = []
    for i, q in enumerate(p["questions"][:n], 1):
        opts = list(q["options"])
        if shuffle:
            opts = opts[1:] + opts[:1]
        out.append({"q": i, "text": q["stem"], "options": opts, "settled": True})
    return out


def _config(tmp_path, api_key=""):
    cfg = Config(tmp_path / "config.json")
    cfg.data["ai"]["api_key"] = api_key
    cfg.data["ai"]["max_retries"] = 0
    cfg.data["ai"]["timeout"] = 2
    return cfg


def test_full_pipeline_bank_only_with_reordered_options(env):
    tmp_path = env
    scan = _paper_questions(5, shuffle=True)
    backend = FakeBackend(scan, tmp_path)
    events = []
    agent = Agent(config=_config(tmp_path), emit=lambda e, p: events.append((e, p)), backend=backend)
    res = agent.run(total=6, mode="bank_only", auto_answer=True)
    assert res["status"] == "verified" and res["ok"] is True
    assert res["solve"]["stats"] == {"total": 5, "bank": 5, "ai": 0, "unsolved": 0}
    assert backend.answer_calls == 1
    run_dir = tmp_path / "runs" / res["run_id"]
    for name in ("run.json", "scan.json", "answers.json", "answer-run.json", "answer-run.log", "verify.json", "report.md"):
        assert (run_dir / name).is_file(), name
    doc = json.loads((run_dir / "answers.json").read_text(encoding="utf-8"))
    # Live option order differs from the bank's original scan, so letters must follow live order.
    orig = _make_bank()
    p = orig["papers"][0]
    for item, q in zip(doc["items"], p["questions"][:5]):
        assert item["pick"] == q["pick"] and item["source"] == "bank"
        live_idx = [option_body(o) for o in item["options"]].index(q["pick"])
        assert item["answer"] == chr(65 + live_idx)
    verify = json.loads((run_dir / "verify.json").read_text(encoding="utf-8"))
    assert verify["ok"] and verify["verified"] == 5 and verify["approximate"] is False
    report = (run_dir / "report.md").read_text(encoding="utf-8-sig")
    assert "逐题解析" in report and "已校验" in report and "合成题库题目1" in report
    names = [e for e, _ in events]
    assert names.count("solve_progress") == 5 and "verify_result" in names and "run_finished" in names


def test_no_write_rerun_verified_via_prior_mapping(env):
    tmp_path = env
    scan = _paper_questions(3)
    b1 = FakeBackend(scan, tmp_path)
    agent = Agent(config=_config(tmp_path), backend=b1)
    r1 = agent.run(total=3, mode="bank_only")
    assert r1["status"] == "verified"
    # Second run: client already has the answers selected, so no files are rewritten.
    b2 = FakeBackend(scan, tmp_path, already_selected=True)
    b2.dir = b1.dir
    b2.saved = dict(b1.saved)
    agent2 = Agent(config=_config(tmp_path), backend=b2)
    r2 = agent2.run(total=3, mode="bank_only")
    assert r2["status"] == "verified", r2
    verify = json.loads((tmp_path / "runs" / r2["run_id"] / "verify.json").read_text(encoding="utf-8"))
    assert verify["counts"].get("ok_already_selected") == 3


def test_ai_fills_unknown_and_failure_stops_before_clicking(env):
    tmp_path = env
    scan = _paper_questions(1)
    scan.append({"q": 2, "text": "这是一道历史题库里从未出现过的新题目，请选择正确的选项。", "options": ["A. 甲选项", "B. 乙选项", "C. 丙选项", "D. 丁选项"], "settled": True})

    def fake_ai(stem, options, settings, cache, use_cache=True):
        return {"answer": "B", "pick": "乙选项", "explanation": "乙选项符合题意。", "mnemonic": "新题选乙", "source": "ai", "model": "fake-model", "confidence": 0.88}

    backend = FakeBackend(scan, tmp_path)
    events = []
    agent = Agent(config=_config(tmp_path, api_key="test-key"), backend=backend, ai_solver=fake_ai, emit=lambda e, p: events.append((e, p)))
    res = agent.run(total=2, mode="bank_first")
    assert res["status"] == "verified"
    assert res["solve"]["stats"] == {"total": 2, "bank": 1, "ai": 1, "unsolved": 0}
    doc = json.loads((tmp_path / "runs" / res["run_id"] / "answers.json").read_text(encoding="utf-8"))
    assert doc["items"][1]["source"] == "ai" and doc["items"][1]["answer"] == "B" and doc["items"][1]["explanation"] == "乙选项符合题意。"
    report = (tmp_path / "runs" / res["run_id"] / "report.md").read_text(encoding="utf-8-sig")
    assert "乙选项符合题意" in report and "AI" in report

    # The AI-answered question is now learned locally, so test the "not configured"
    # path with a different unknown question.  (Re-seeing the solved one should
    # reuse the answer without any API key.)
    scan_unknown = [dict(x) for x in scan]
    scan_unknown[1] = {**scan[1], "text": "另一道从未出现且尚未配置 AI 的新题目编号二，请选择正确答案。"}
    backend2 = FakeBackend(scan_unknown, tmp_path)
    agent2 = Agent(config=_config(tmp_path, api_key=""), backend=backend2)
    res2 = agent2.run(total=2, mode="bank_first")
    assert res2["status"] == "needs_attention" and res2["ok"] is False
    assert backend2.answer_calls == 0
    assert res2["solve"]["stats"]["unsolved"] == 1
    assert "AI 未配置" in res2["solve"]["unsolved"][0]["reason"]
    assert Path(res2["report_path"]).is_file()


def test_fatal_ai_error_does_not_hammer_or_click(env):
    tmp_path = env
    scan = [{"q": i, "text": f"完全未见过的新题目编号{i}，用于测试致命错误处理。", "options": ["A. 甲", "B. 乙", "C. 丙", "D. 丁"], "settled": True} for i in range(1, 4)]
    calls = []

    def bad_ai(*args, **kwargs):
        calls.append(1)
        raise AIError("API Key 无效或未授权（HTTP 401）", fatal=True, status=401)

    backend = FakeBackend(scan, tmp_path)
    agent = Agent(config=_config(tmp_path, api_key="bad"), backend=backend, ai_solver=bad_ai)
    res = agent.run(total=3, mode="bank_first")
    assert res["status"] == "needs_attention" and backend.answer_calls == 0
    assert len(calls) == 1
    assert all("API Key 无效" in u["reason"] for u in res["solve"]["unsolved"])


def test_save_config_redacts_key_and_keeps_existing(env):
    tmp_path = env
    agent = Agent(config=_config(tmp_path), backend=FakeBackend([], tmp_path))
    pub = agent.save_config({"ai": {"api_key": "test-key-not-a-real-secret", "model": "deepseek-reasoner"}})
    assert pub["ai"]["api_key_set"] is True and "api_key" not in pub["ai"] and "not-a-real-secret" not in json.dumps(pub)
    assert agent.config.ai["api_key"] == "test-key-not-a-real-secret" and agent.config.ai["model"] == "deepseek-reasoner"
    # Blank / masked key on later saves must not wipe the stored key.
    agent.save_config({"ai": {"api_key": "", "model": "deepseek-chat"}})
    assert agent.config.ai["api_key"] == "test-key-not-a-real-secret" and agent.config.ai["model"] == "deepseek-chat"
    agent.save_config({"ai": {"clear_api_key": True}})
    assert agent.config.ai["api_key"] == ""


def test_status_shape(env):
    tmp_path = env
    agent = Agent(config=_config(tmp_path), backend=FakeBackend([], tmp_path))
    st = agent.status()
    assert st["version"] == "1.5.1" and st["bank"]["stats"]["questions"] == SYNTHETIC_COUNT
    assert st["ai"]["ready"] is False and st["ai"]["api_key_set"] is False
    assert "client" in st and "saved_reader" in st


def test_review_page_scan_stops_before_ai_or_bank_learning(tmp_path, monkeypatch):
    monkeypatch.setenv("TTLX_HOME", str(tmp_path))
    monkeypatch.setenv("TTLX_LEGACY_DIR", str(tmp_path / "_no_legacy"))

    class ReviewBackend:
        def status(self):
            return {"running": True, "installed": True, "answer_root": str(tmp_path), "paper_dirs": [], "latest_paper": None}

        def scan(self, *args, **kwargs):
            raise ReviewPageError("检测到当前是错题本 / 试题解析等查看页面，不是正在作答的选择题页面。")

    calls = []

    def fake_ai(*args, **kwargs):
        calls.append(1)
        return {"answer": "B", "pick": "乙选项"}

    agent = Agent(config=_config(tmp_path, api_key="test-key"), backend=ReviewBackend(), ai_solver=fake_ai)
    with pytest.raises(ReviewPageError):
        agent.run(total=1, mode="bank_first")

    assert calls == []
    assert agent.questions.stats()["total"] == 0
    runs = list((tmp_path / "runs").iterdir())
    assert len(runs) == 1
    meta = json.loads((runs[0] / "run.json").read_text(encoding="utf-8"))
    assert meta["status"] == "error" and "错题本" in meta["message"]
    assert not (runs[0] / "answers.json").exists()
