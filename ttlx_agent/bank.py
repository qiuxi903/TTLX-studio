"""Question bank built from the historical practice artifacts.

Sources are the scans / answer sheets / explanation documents produced by the
original PowerShell helper.  Each paper is normalised into a list of questions
with stem, options, correct option text and explanation.  Lookups use the stem
(never the question number, which is randomised by the client).
"""

from __future__ import annotations

import copy
import json
import re
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Iterable

from .normalize import norm, option_body, stem_key, valid_choice
from .paths import bank_file, data_dir, legacy_dir
from .storage import Database, db_path


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _clean_expl(value: Any) -> tuple[str, str]:
    """Accept the several explanation field names used across papers."""
    if not isinstance(value, dict):
        return "", ""
    explain = value.get("explain") or value.get("why") or value.get("explanation") or ""
    memo = value.get("memo") or value.get("hook") or value.get("mnemonic") or ""
    explain = str(explain).strip()
    memo = str(memo).strip()
    if explain in {"（待补充）", "(待补充)", "待补充"}:
        explain = ""
    if memo in {"（待补充）", "(待补充)", "待补充"}:
        memo = ""
    return explain, memo


def parse_explanation_markdown(path: Path) -> dict[int, dict[str, Any]]:
    """Parse ``### Qn → **X**`` sections with stem, options, 解析 and 秒记."""
    text = path.read_text(encoding="utf-8-sig")
    pattern = re.compile(r"(?m)^### Q(\d+)\s*(?:→|->)\s*\*\*([A-D])\*\*\s*$")
    matches = list(pattern.finditer(text))
    out: dict[int, dict[str, Any]] = {}
    for i, m in enumerate(matches):
        q = int(m.group(1))
        letter = m.group(2)
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[m.end():end]
        stem_m = re.search(r"(?m)^>\s?(.*)$", body)
        stem = stem_m.group(1).strip() if stem_m else ""
        options: list[str] = []
        for line in body.splitlines():
            s = line.strip()
            if not s.startswith("- "):
                continue
            s = s[2:].strip()
            if s.endswith("✅"):
                s = s[:-1].strip()
            if s.startswith("**") and s.endswith("**"):
                s = s[2:-2].strip()
            if re.match(r"^[A-D][.．、]", s):
                options.append(s)
        explain_m = re.search(r"\*\*解析\*\*[：:]\s*(.+?)(?:\n\s*\n|\Z)", body, re.S)
        memo_m = re.search(r"\*\*秒记\*\*[：:]\s*(.+?)(?:\n\s*\n|\Z)", body, re.S)
        explain = explain_m.group(1).strip() if explain_m else ""
        memo = memo_m.group(1).strip() if memo_m else ""
        if explain in {"（待补充）", "(待补充)"}:
            explain = ""
        if memo in {"（待补充）", "(待补充)"}:
            memo = ""
        out[q] = {
            "q": q,
            "answer": letter,
            "stem": stem,
            "options": options,
            "explanation": explain,
            "mnemonic": memo,
        }
    return out


def _question(
    q: int,
    stem: str,
    options: Iterable[str],
    answer: str,
    *,
    pick: str | None = None,
    explanation: str = "",
    mnemonic: str = "",
) -> dict[str, Any] | None:
    options = [str(o).strip() for o in options if str(o).strip()]
    stem = str(stem or "").strip()
    if not stem or len(options) < 4:
        return None
    answer = str(answer or "").strip().upper()[:1]
    body = pick.strip() if pick else ""
    if body:
        body = option_body(body)
    if not body and answer and "A" <= answer <= "Z":
        idx = ord(answer) - 65
        if 0 <= idx < len(options):
            body = option_body(options[idx])
    if not body:
        return None
    return {
        "q": int(q),
        "stem": stem,
        "stem_key": stem_key(stem),
        "options": options,
        "answer": answer,
        "pick": body,
        "explanation": explanation.strip(),
        "mnemonic": mnemonic.strip(),
    }


def _from_markdown(paper_id: str, title: str, date: str, subject: str, md: Path, sources: list[str]) -> dict[str, Any]:
    parsed = parse_explanation_markdown(md)
    questions = []
    for q in sorted(parsed):
        it = parsed[q]
        rec = _question(
            q,
            it["stem"],
            it["options"],
            it["answer"],
            explanation=it["explanation"],
            mnemonic=it["mnemonic"],
        )
        if rec:
            questions.append(rec)
    return {
        "id": paper_id,
        "title": title,
        "date": date,
        "subject": subject,
        "kind": "practice",
        "count": len(questions),
        "sources": sources,
        "questions": questions,
    }


def _from_scan_and_answers(
    paper_id: str,
    title: str,
    date: str,
    subject: str,
    scan_path: Path,
    answers_path: Path,
    *,
    explanations: dict[str, Any] | None = None,
    sources: list[str] | None = None,
) -> dict[str, Any]:
    scan = _load_json(scan_path)
    ans_doc = _load_json(answers_path)
    answers = ans_doc.get("answers") or {}
    by_q = {int(it.get("q")): it for it in scan if isinstance(it, dict) and str(it.get("q", "")).isdigit()}
    questions = []
    for q in sorted(by_q):
        it = by_q[q]
        if not valid_choice(it):
            continue
        letter = str(answers.get(str(q)) or "").strip().upper()
        if len(letter) != 1 or letter not in "ABCD":
            continue
        idx = ord(letter) - 65
        options = [str(o) for o in it.get("options") or []]
        if idx >= len(options):
            continue
        explain, memo = _clean_expl((explanations or {}).get(str(q)))
        rec = _question(q, str(it.get("text") or ""), options, letter, explanation=explain, mnemonic=memo)
        if rec:
            questions.append(rec)
    return {
        "id": paper_id,
        "title": title,
        "date": date,
        "subject": subject,
        "kind": "practice",
        "count": len(questions),
        "sources": sources or [],
        "questions": questions,
    }


def build_bank(legacy: Path | None = None) -> dict[str, Any]:
    """Build the complete bank from the legacy helper folder."""
    root = Path(legacy) if legacy else legacy_dir()
    answers_dir = root / "answers"
    archive = root / "archive"
    if not answers_dir.is_dir():
        raise FileNotFoundError(f"找不到历史题库目录: {answers_dir}")

    def rel(p: Path) -> str:
        try:
            return p.relative_to(root).as_posix()
        except ValueError:
            return str(p)

    papers: list[dict[str, Any]] = []

    # 1) 20261208 — markdown is canonical (includes explanations).
    md = answers_dir / "20261208-解析.md"
    if md.exists():
        p = _from_markdown(
            "20261208", "历史练习 20261208", "2026-12-08", "计算机硬件基础（选择题 1-65）",
            md, [rel(md), rel(answers_dir / "20261208.json"), rel(answers_dir / "backup-20261208" / "scan-result.json")],
        )
        if p["questions"]:
            papers.append(p)

    # 2) 20261208-p2 — scan + answers only.
    scan140 = archive / "scan-result.json"
    ans140 = answers_dir / "20261208-p2.json"
    if scan140.exists() and ans140.exists():
        doc = _load_json(ans140)
        p = _from_scan_and_answers(
            "20261208-p2", "历史练习 20261208-p2", "2026-12-08",
            str(doc.get("subject") or "计算机基础 + 信创 + 多媒体"), scan140, ans140,
            sources=[rel(scan140), rel(ans140)],
        )
        if p["questions"]:
            papers.append(p)

    # 3) 20261209 — markdown canonical; answers final cross-check.
    md = answers_dir / "20261209-解析.md"
    if md.exists():
        p = _from_markdown(
            "20261209", "历史练习 20261209", "2026-12-09", "计算机基础（硬件、外设、存储）选择题 1-65",
            md, [rel(md), rel(answers_dir / "20261209.json"), rel(answers_dir / "20261209-explanations.json")],
        )
        if p["questions"]:
            papers.append(p)

    # 4) 20261214 — choice questions + explanations.
    md = answers_dir / "20261214-解析.md"
    if md.exists():
        p = _from_markdown(
            "20261214", "历史练习 20261214", "2026-12-14", "计算机外部设备（技能高考）",
            md, [rel(md), rel(answers_dir / "20261214.json"), rel(answers_dir / "20261214-explanations.json")],
        )
        if p["questions"]:
            papers.append(p)

    # 5) 20261214b — second history paper, scan + answers.
    scan_b = root / "scan-20261214-b.json"
    ans_b = answers_dir / "20261214-b.json"
    if scan_b.exists() and ans_b.exists():
        p = _from_scan_and_answers(
            "20261214b", "历史练习 20261214b", "2026-12-14", "计算机基础（第二套）", scan_b, ans_b,
            sources=[rel(scan_b), rel(ans_b), rel(answers_dir / "answer-run-20261214-b.log")],
        )
        if p["questions"]:
            papers.append(p)

    # 6) 20261206 — only the answer sheet survived; keep it visible.
    ans_only = answers_dir / "20261206.json"
    if ans_only.exists():
        doc = _load_json(ans_only)
        papers.append({
            "id": "20261206",
            "title": "历史练习 20261206",
            "date": "2026-12-06",
            "subject": str(doc.get("subject") or "计算机基础"),
            "kind": "answers_only",
            "count": len(doc.get("answers") or {}),
            "sources": [rel(ans_only)],
            "questions": [],
            "answers": doc.get("answers") or {},
        })

    index: dict[str, dict[str, Any]] = {}
    conflicts: list[dict[str, Any]] = []
    for p in papers:
        for q in p.get("questions") or []:
            key = q["stem_key"]
            entry = {
                "paper_id": p["id"],
                "q": q["q"],
                "answer": q["answer"],
                "pick": q["pick"],
                "explanation": q["explanation"],
                "mnemonic": q["mnemonic"],
                "stem": q["stem"],
            }
            old = index.get(key)
            if old is None:
                index[key] = entry
                continue
            if norm(old["pick"]) == norm(entry["pick"]):
                # Same question seen again: enrich missing explanation only.
                if not old["explanation"] and entry["explanation"]:
                    old["explanation"] = entry["explanation"]
                    old["mnemonic"] = old["mnemonic"] or entry["mnemonic"]
                continue
            conflicts.append({"stem_key": key, "kept": old, "other": entry})

    question_papers = [p for p in papers if p.get("questions")]
    total_q = sum(len(p["questions"]) for p in question_papers)
    explained = sum(1 for p in question_papers for q in p["questions"] if q["explanation"])
    bank = {
        "version": 1,
        "built_at": datetime.now().isoformat(timespec="seconds"),
        "source": str(root),
        "stats": {
            "papers": len(papers),
            "question_papers": len(question_papers),
            "questions": total_q,
            "unique_stems": len(index),
            "explained": explained,
            "conflicts": len(conflicts),
        },
        "papers": papers,
        "index": index,
        "conflicts": conflicts,
    }
    return bank


def _bank_db(path: Path | None = None) -> Database:
    """Resolve the SQLite database for a legacy-style bank path.

    ``path`` may be a ``bank.json`` (legacy) or a ``*.db`` path; either way the
    data lives in the SQLite database in that directory.
    """
    if path is None:
        target = db_path()
    else:
        p = Path(path)
        target = p if p.suffix.lower() in (".db", ".sqlite", ".sqlite3") else p.with_name("ttlx.db")
    return Database(target)


def load_bank_data(db: Database | None = None) -> dict[str, Any]:
    """Reassemble the historical bank dict from SQLite tables."""
    db = db or Database()
    with db.read() as conn:
        papers = [json.loads(r["data_json"]) for r in conn.execute("SELECT data_json FROM bank_papers ORDER BY position ASC, rowid ASC")]
        entries = conn.execute("SELECT * FROM bank_entries ORDER BY rowid ASC").fetchall()
        meta_rows = conn.execute("SELECT key, value FROM bank_meta").fetchall()
    index: dict[str, dict[str, Any]] = {}
    conflicts: list[dict[str, Any]] = []
    for r in entries:
        data = json.loads(r["data_json"])
        if r["variant"] == "primary":
            index[str(r["stem_key"])] = data
        else:
            kept = index.get(str(r["stem_key"])) or {}
            conflicts.append({"stem_key": str(r["stem_key"]), "kept": kept, "other": data})
    out: dict[str, Any] = {}
    for r in meta_rows:
        try:
            out[str(r["key"])] = json.loads(r["value"])
        except Exception:
            out[str(r["key"])] = r["value"]
    out.setdefault("version", 1)
    out.setdefault("built_at", None)
    out.setdefault("source", "")
    out.setdefault("stats", {})
    out["papers"] = papers
    out["index"] = index
    out["conflicts"] = conflicts
    return out


def save_bank(bank: dict[str, Any], path: Path | None = None) -> Path:
    """Persist the bank into SQLite (legacy callers pass ``bank.json`` paths)."""
    db = _bank_db(path)
    db.connect()
    papers = [p for p in (bank.get("papers") or []) if isinstance(p, dict)]
    index = bank.get("index") if isinstance(bank.get("index"), dict) else {}
    conflicts = [c for c in (bank.get("conflicts") or []) if isinstance(c, dict)]
    meta = {k: v for k, v in bank.items() if k not in ("papers", "index", "conflicts")}
    with db.tx() as conn:
        conn.execute("DELETE FROM bank_papers")
        for i, paper in enumerate(papers):
            pid = str(paper.get("id") or f"paper-{i}")
            conn.execute("INSERT OR REPLACE INTO bank_papers(id, position, data_json) VALUES (?,?,?)", (pid, i, json.dumps(paper, ensure_ascii=False)))
        conn.execute("DELETE FROM bank_entries")
        for skey, entry in index.items():
            if not isinstance(entry, dict):
                continue
            conn.execute(
                "INSERT OR REPLACE INTO bank_entries(stem_key, variant, paper_id, q, answer, pick, explanation, mnemonic, stem, data_json) "
                "VALUES (?,?,?,?,?,?,?,?,?,?)",
                (str(skey), "primary", entry.get("paper_id"), entry.get("q"), entry.get("answer"), entry.get("pick"),
                 entry.get("explanation"), entry.get("mnemonic"), entry.get("stem"), json.dumps(entry, ensure_ascii=False)),
            )
        for c in conflicts:
            other = c.get("other")
            if not isinstance(other, dict):
                continue
            skey = str(c.get("stem_key") or other.get("stem_key") or "")
            if not skey:
                continue
            variant = "alt:" + str(other.get("paper_id") or "") + ":" + str(other.get("q") or "")
            conn.execute(
                "INSERT OR REPLACE INTO bank_entries(stem_key, variant, paper_id, q, answer, pick, explanation, mnemonic, stem, data_json) "
                "VALUES (?,?,?,?,?,?,?,?,?,?)",
                (skey, variant, other.get("paper_id"), other.get("q"), other.get("answer"), other.get("pick"),
                 other.get("explanation"), other.get("mnemonic"), other.get("stem"), json.dumps(other, ensure_ascii=False)),
            )
        conn.execute("DELETE FROM bank_meta")
        for k, v in meta.items():
            conn.execute("INSERT OR REPLACE INTO bank_meta(key, value) VALUES (?,?)", (str(k), json.dumps(v, ensure_ascii=False)))
    db.close()
    return Path(path) if path else bank_file()


def empty_bank() -> dict[str, Any]:
    """Return a valid, empty bank for a fresh install without legacy data."""
    return {
        "version": 1,
        "built_at": datetime.now().isoformat(timespec="seconds"),
        "source": "",
        "stats": {
            "papers": 0,
            "question_papers": 0,
            "questions": 0,
            "unique_stems": 0,
            "explained": 0,
            "conflicts": 0,
        },
        "papers": [],
        "index": {},
        "conflicts": [],
    }


class Bank:
    def __init__(self, data: dict[str, Any], path: Path | None = None):
        self.data = data
        self.path = path
        self.index: dict[str, dict[str, Any]] = data.get("index") or {}
        # Same stem can appear with different option sets (and therefore a
        # different correct option).  Keep every variant and pick the one whose
        # answer text actually exists in the live options.
        self._alternates: dict[str, list[dict[str, Any]]] = {}
        for c in data.get("conflicts") or []:
            key = c.get("stem_key") or stem_key((c.get("other") or {}).get("stem"))
            if key and c.get("other"):
                self._alternates.setdefault(key, []).append(c["other"])

    @classmethod
    def load(cls, path: Path | None = None, *, build_if_missing: bool = True) -> "Bank":
        """Load the bank from SQLite.

        The first call on a fresh data directory seeds the legacy tables from
        the historical helper artifacts (or an empty bank when none exist).
        """
        db = _bank_db(path)
        target = Path(path) if path else bank_file()
        try:
            with db.read() as conn:
                has_meta = conn.execute("SELECT COUNT(*) FROM bank_meta").fetchone()[0] > 0
                has_papers = conn.execute("SELECT COUNT(*) FROM bank_papers").fetchone()[0] > 0
                has_entries = conn.execute("SELECT COUNT(*) FROM bank_entries").fetchone()[0] > 0
                seeded = has_meta or has_papers or has_entries
            if seeded:
                data = load_bank_data(db)
                db.close()
                return cls(data, target)
            if not build_if_missing:
                raise FileNotFoundError(f"题库数据不存在: {db.path}")
            try:
                data = build_bank()
            except FileNotFoundError:
                # A fresh checkout has no legacy helper directory.  It starts with
                # an empty bank and grows from answers learned through the app.
                data = empty_bank()
            save_bank(data, target)
            return cls(data, target)
        finally:
            db.close()

    @property
    def stats(self) -> dict[str, Any]:
        return dict(self.data.get("stats") or {})

    @property
    def papers(self) -> list[dict[str, Any]]:
        return list(self.data.get("papers") or [])

    def lookup(self, stem: str, options: list[str] | None = None, *, cutoff: float = 0.93, allow_fuzzy: bool = True) -> dict[str, Any] | None:
        """Resolve a live question to a bank entry by stem, then verify the pick exists in live options."""
        key = stem_key(stem)
        if not key:
            return None
        candidates = ([self.index[key]] if key in self.index else []) + self._alternates.get(key, [])
        for entry in candidates:
            if self._pick_in_options(entry["pick"], options):
                return {**copy.deepcopy(entry), "match": "exact", "score": 1.0}
        if not allow_fuzzy:
            return None
        best_key, best_score = "", 0.0
        for k in self.index:
            # Length gate keeps the scan fast and avoids silly matches.
            if abs(len(k) - len(key)) > max(6, len(key) // 5):
                continue
            score = SequenceMatcher(None, key, k).ratio()
            if score > best_score:
                best_key, best_score = k, score
        if best_score >= cutoff and best_key:
            fuzzy_candidates = ([self.index[best_key]] if best_key in self.index else []) + self._alternates.get(best_key, [])
            for candidate in fuzzy_candidates:
                if self._pick_in_options(candidate["pick"], options):
                    return {**copy.deepcopy(candidate), "match": "fuzzy", "score": round(best_score, 4)}
        return None

    @staticmethod
    def _pick_in_options(pick: str, options: list[str] | None) -> bool:
        if not options:
            return True
        target = norm(pick)
        if not target:
            return False
        for opt in options:
            if norm(option_body(opt)) == target or norm(opt) == target:
                return True
        return False

    def summary(self) -> dict[str, Any]:
        return {
            "stats": self.stats,
            "built_at": self.data.get("built_at"),
            "source": self.data.get("source"),
            "papers": [
                {k: v for k, v in p.items() if k not in {"questions", "answers"}}
                | {"count": p.get("count", len(p.get("questions") or []))}
                for p in self.papers
            ],
        }
