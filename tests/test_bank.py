"""Question-bank tests using only synthetic data shipped with this repository."""

from __future__ import annotations

import copy
import json

import pytest

from ttlx_agent.bank import Bank, build_bank, empty_bank, parse_explanation_markdown, save_bank
from ttlx_agent.normalize import option_body, stem_key
from ttlx_agent.paths import legacy_dir
from ttlx_agent.questions import flatten_bank

OPTIONS = ["A. 选项甲", "B. 选项乙", "C. 选项丙", "D. 选项丁"]
STEM = "合成测试题目：在下列关于存储器的四种说法之中，选择唯一正确的一项（  ）。"


def _entry(q: int, stem: str, answer: str, *, explanation: str = "") -> dict:
    return {
        "q": q,
        "stem": stem,
        "stem_key": stem_key(stem),
        "options": list(OPTIONS),
        "answer": answer,
        "pick": option_body(OPTIONS[ord(answer) - 65]),
        "explanation": explanation,
        "mnemonic": "",
    }


def _paper(pid: str, questions: list[dict], *, explained: bool = False) -> dict:
    out = copy.deepcopy(questions)
    if explained:
        for q in out:
            q["explanation"] = f"合成解析：{q['pick']} 是正确选项。"
    return {
        "id": pid,
        "title": f"合成试卷 {pid}",
        "kind": "practice",
        "count": len(out),
        "sources": [f"synthetic-{pid}.json"],
        "questions": out,
    }


def _bank() -> dict:
    q1 = _entry(1, STEM, "B", explanation="合成解析：选项乙符合题意。")
    q2 = _entry(2, "合成测试题目二：以下哪一项是示例配置？", "C")
    return {
        "version": 1,
        "built_at": "2026-01-01T00:00:00",
        "source": "synthetic",
        "stats": {
            "papers": 2, "question_papers": 2, "questions": 3,
            "unique_stems": 2, "explained": 1, "conflicts": 0,
        },
        "papers": [_paper("p1", [q1, q2]), _paper("p2", [q1])],
        "index": {
            stem_key(STEM): {
                "paper_id": "p1", "q": 1, "answer": "B", "pick": "选项乙",
                "explanation": "合成解析：选项乙符合题意。", "mnemonic": "", "stem": STEM,
            },
            q2["stem_key"]: {
                "paper_id": "p1", "q": 2, "answer": "C", "pick": "选项丙",
                "explanation": "", "mnemonic": "", "stem": q2["stem"],
            },
        },
        "conflicts": [],
    }


def test_exact_lookup_by_stem_not_number():
    bank = Bank(_bank())
    hit = bank.lookup(STEM, OPTIONS)
    assert hit and hit["pick"] == "选项乙" and hit["match"] == "exact"
    assert "选项乙符合题意" in hit["explanation"]
    # Whitespace / bracket width differences still resolve.
    messy = STEM.replace("（", "(").replace("）", ")").replace("：", ": ").replace(" ", "   ")
    hit2 = bank.lookup(messy, OPTIONS)
    assert hit2 and hit2["pick"] == "选项乙"


def test_fuzzy_lookup_tolerates_minor_difference():
    bank = Bank(_bank())
    near = STEM.replace("四种说法", "四种表述")
    hit = bank.lookup(near, OPTIONS)
    assert hit and hit["pick"] == "选项乙" and hit["match"] == "fuzzy" and hit["score"] >= 0.93


def test_conflicting_option_sets_pick_live_variant():
    data = _bank()
    main = data["index"][stem_key(STEM)]
    other = {**main, "pick": "选项丙", "answer": "C", "explanation": ""}
    data["conflicts"] = [{"stem_key": stem_key(STEM), "kept": main, "other": other}]
    bank = Bank(data)
    # The primary answer text is absent from these live options, so the
    # alternate answer text wins; an unrelated option set must not match.
    live = ["A. 选项甲", "B. 选项丁", "C. 选项丙", "D. 选项戊"]
    assert bank.lookup(STEM, live)["pick"] == "选项丙"
    unrelated = ["A. 键盘", "B. 打印机", "C. 显示器", "D. 硬盘"]
    assert bank.lookup(STEM, unrelated) is None


def test_flatten_bank_merges_sources_and_keeps_variants():
    data = _bank()
    flat = flatten_bank(data)
    assert len(flat) == 2
    first = next(x for x in flat if x["stem"] == STEM)
    assert first["sources"] == ["合成试卷 p1", "合成试卷 p2"]
    assert first["source_ids"] == ["p1", "p2"]
    # Same stem with a different correct option is a separate variant.
    variant = _entry(1, STEM, "C")
    data["papers"] = [_paper("p1", [data["papers"][0]["questions"][0], variant])]
    assert len(flatten_bank(data)) == 2


def test_markdown_parser_reads_synthetic_sections(tmp_path):
    path = tmp_path / "synthetic.md"
    path.write_text(
        "# 合成题目\n\n"
        "### Q1 → **B**\n"
        "> 合成题干一：请选择正确选项。\n"
        "- A. 选项甲\n- B. 选项乙 ✅\n- C. 选项丙\n- D. 选项丁\n\n"
        "**解析**：这是合成解析。\n\n**秒记**：合成口诀。\n\n"
        "### Q2 → **D**\n"
        "> 合成题干二：请选择正确选项。\n"
        "- A. 甲\n- B. 乙\n- C. 丙\n- D. 丁 ✅\n\n"
        "**解析**：(待补充)\n\n**秒记**：(待补充)\n",
        encoding="utf-8",
    )
    parsed = parse_explanation_markdown(path)
    assert len(parsed) == 2
    assert parsed[1]["answer"] == "B" and parsed[1]["stem"] == "合成题干一：请选择正确选项。"
    assert parsed[1]["options"][1].startswith("B.") and len(parsed[1]["options"]) == 4
    assert parsed[1]["explanation"] == "这是合成解析。" and parsed[1]["mnemonic"] == "合成口诀。"
    assert parsed[2]["explanation"] == "" and parsed[2]["mnemonic"] == ""


def test_fresh_install_loads_empty_bank_without_legacy_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("TTLX_LEGACY_DIR", str(tmp_path / "missing-legacy"))
    target = tmp_path / "data" / "bank.json"
    bank = Bank.load(target, build_if_missing=True)
    assert bank.stats["questions"] == 0 and bank.papers == []
    # v1.5.0: bank data is stored in SQLite; no legacy bank.json is written.
    db = tmp_path / "data" / "ttlx.db"
    assert db.is_file() and not target.exists()
    from ttlx_agent.storage import Database
    from ttlx_agent.bank import load_bank_data
    saved = load_bank_data(Database(db))
    assert saved["papers"] == [] and saved["index"] == {} and saved["conflicts"] == []
    # Reloading the empty database must remain a valid, usable Bank.
    again = Bank.load(target, build_if_missing=False)
    assert again.lookup("任何题目", OPTIONS) is None
    assert empty_bank()["stats"]["questions"] == 0


def test_missing_legacy_is_still_an_explicit_error_for_build(tmp_path):
    with pytest.raises(FileNotFoundError):
        build_bank(tmp_path / "not-there")


def test_legacy_import_is_opt_in_and_ignores_sibling_helper(tmp_path, monkeypatch):
    monkeypatch.delenv("TTLX_LEGACY_DIR", raising=False)
    home = tmp_path / "project"
    data = home / "data"
    data.mkdir(parents=True)
    sibling = tmp_path / "ttlx-choice-helper" / "answers"
    sibling.mkdir(parents=True)
    monkeypatch.setenv("TTLX_HOME", str(home))
    assert legacy_dir() == home / "legacy"
    bank = Bank.load(data / "bank.json", build_if_missing=True)
    assert bank.stats["questions"] == 0 and bank.papers == []


def test_save_bank_round_trips_empty_bank(tmp_path):
    target = tmp_path / "bank.json"
    save_bank(empty_bank(), target)
    # v1.5.0: persisted into SQLite (ttlx.db next to the legacy path).
    from ttlx_agent.storage import Database
    from ttlx_agent.bank import load_bank_data
    db = tmp_path / "ttlx.db"
    assert db.is_file() and not target.exists()
    assert load_bank_data(Database(db))["stats"]["papers"] == 0
    reloaded = Bank.load(target, build_if_missing=False)
    assert reloaded.stats["papers"] == 0
