"""Flat, question-centric bank shared by choice questions and WLKS MySQL tasks.

v1.5.0+: backed by SQLite (``data/ttlx.db``).  Row-level INSERT/UPDATE/DELETE
replace whole-file JSON rewrites; search and filters run in SQL with LIMIT/OFFSET
paging.  All historical public methods keep their signatures and dict shapes so
the agent, bridge and UI need no protocol changes.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

from .normalize import norm, option_body, stem_key
from .storage import (
    Database,
    _INSERT_QUESTION_SQL,
    _UPSERT_QUESTION_SQL,
    _bind,
    _question_to_row,
    _row_to_question,
    db_path,
)


AI_SOURCE_LABEL = "AI 智能解题"
AI_ORIGIN = "ai"
KINDS = ("choice", "mysql_practical")


def questions_file() -> Path:
    """Legacy JSON path (kept for compatibility; storage is SQLite now)."""
    from .paths import data_dir

    return data_dir() / "questions.json"


def _choice_id(stem_key_value: str, pick: str) -> str:
    raw = stem_key_value + "|" + norm(pick)
    return "choice-" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def _practical_signature(item: dict[str, Any]) -> tuple[str, tuple[str, ...]]:
    """Identity of a MySQL practical task: database + normalised task texts.

    The WLKS client may render the same question with different whitespace or
    quote styles between scans, so the raw full-text hash is not stable enough.
    """
    db = str(item.get("database") or "").strip().casefold()
    tasks = item.get("tasks") or []
    # Different WLKS windows render curly vs straight quotes; normalise them.
    quote_map = str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'", "＂": '"', "＇": "'"})
    norm_tasks = tuple(re.sub(r"\s+", "", str(t.get("text") or "").translate(quote_map)) for t in tasks)
    return db, norm_tasks


def flatten_bank(bank: dict[str, Any]) -> list[dict[str, Any]]:
    """Turn the paper-oriented legacy bank into individual question records.

    Same stem + same correct option text is one question (sources merged);
    same stem with a different option set / correct text stays a separate variant.
    """
    items: dict[str, dict[str, Any]] = {}
    for paper in bank.get("papers") or []:
        if paper.get("kind") == "answers_only":
            continue
        for q in paper.get("questions") or []:
            key = q.get("stem_key") or stem_key(q.get("stem"))
            pick = q.get("pick") or ""
            qid = _choice_id(key, pick)
            item = items.get(qid)
            if item is None:
                item = {
                    "id": qid,
                    "kind": "choice",
                    "type_label": "单选",
                    "title": q.get("stem") or "",
                    "stem": q.get("stem") or "",
                    "stem_key": key,
                    "options": list(q.get("options") or []),
                    "answer": q.get("answer") or "",
                    "pick": pick,
                    "explanation": q.get("explanation") or "",
                    "mnemonic": q.get("mnemonic") or "",
                    "sources": [],
                    "source_ids": [],
                    "tags": [],
                }
                items[qid] = item
            pid = paper.get("id") or ""
            ptitle = paper.get("title") or pid
            if pid not in item["source_ids"]:
                item["source_ids"].append(pid)
                item["sources"].append(ptitle)
            if not item["explanation"] and q.get("explanation"):
                item["explanation"] = q.get("explanation")
                item["mnemonic"] = item["mnemonic"] or q.get("mnemonic") or ""
    return list(items.values())


class _DataView(dict):
    """Dict-like live view of the store's legacy JSON shape.

    Reading ``view["items"]`` returns rows from SQLite; assigning
    ``view["items"] = [...]`` atomically replaces the stored rows.  This keeps
    older callers/tests working without a cached whole-file copy.
    """

    def __init__(self, store: "QuestionStore"):
        super().__init__()
        self._store = store

    def __getitem__(self, key: Any) -> Any:
        if key == "items":
            return self._store.items
        if key == "version":
            return 1
        if key == "updated_at":
            return self._store.db.get_meta("questions_updated_at")
        raise KeyError(key)

    def __setitem__(self, key: Any, value: Any) -> None:
        if key == "items" and isinstance(value, list):
            self._store.replace_items([it for it in value if isinstance(it, dict) and it.get("id")])
            return
        super().__setitem__(key, value)

    def get(self, key: Any, default: Any = None) -> Any:
        try:
            return self[key]
        except KeyError:
            return default

    def keys(self):  # type: ignore[override]
        return ["version", "updated_at", "items"]

    def __contains__(self, key: object) -> bool:
        return key in ("version", "updated_at", "items")


class QuestionStore:
    """SQLite-backed question bank.

    ``path`` is accepted for backwards compatibility: a ``*.db`` path selects
    the database file; a legacy ``questions.json`` path maps to ``ttlx.db`` in
    the same directory (tests and callers keep working unchanged).
    """

    def __init__(self, path: Path | str | None = None, *, db: Database | None = None):
        if db is not None:
            self.db = db
            self.path = Path(db.path)
        else:
            if path is None:
                target = db_path()
            else:
                p = Path(path)
                target = p if p.suffix.lower() in (".db", ".sqlite", ".sqlite3") else p.with_name("ttlx.db")
            self.db = Database(target)
            self.path = target
        self._ensure_schema()

    def _ensure_schema(self) -> None:
        self.db.connect()

    # -- legacy compatibility ------------------------------------------------
    @property
    def data(self) -> _DataView:
        """Live compatibility view of the legacy JSON shape (see ``_DataView``)."""
        return _DataView(self)

    @data.setter
    def data(self, value: dict[str, Any]) -> None:
        items = value.get("items") if isinstance(value, dict) else None
        if isinstance(items, list):
            self.replace_items([it for it in items if isinstance(it, dict) and it.get("id")])

    def load(self) -> None:
        # Data is read on demand from SQLite; nothing to cache.
        self.db.connect()

    def save(self) -> None:
        self.db.set_meta("questions_updated_at", datetime.now().isoformat(timespec="seconds"))

    def close(self) -> None:
        self.db.close()

    # -- reads ---------------------------------------------------------------
    def _all(self) -> list[dict[str, Any]]:
        with self.db.read() as conn:
            rows = conn.execute("SELECT * FROM questions ORDER BY position ASC, rowid ASC").fetchall()
        return [_row_to_question(r) for r in rows]

    @property
    def items(self) -> list[dict[str, Any]]:
        return self._all()

    def count(self) -> int:
        with self.db.read() as conn:
            return int(conn.execute("SELECT COUNT(*) FROM questions").fetchone()[0])

    def get(self, qid: str) -> dict[str, Any] | None:
        with self.db.read() as conn:
            row = conn.execute("SELECT * FROM questions WHERE id=?", (str(qid),)).fetchone()
        return _row_to_question(row) if row else None

    def get_many(self, ids: Iterable[str]) -> list[dict[str, Any]]:
        wanted = [str(i) for i in ids if i]
        if not wanted:
            return []
        marks = ",".join("?" for _ in wanted)
        with self.db.read() as conn:
            rows = conn.execute(f"SELECT * FROM questions WHERE id IN ({marks}) ORDER BY position ASC", wanted).fetchall()
        return [_row_to_question(r) for r in rows]

    def stats(self) -> dict[str, Any]:
        with self.db.read() as conn:
            row = conn.execute(
                """
                SELECT
                  COUNT(*) AS total,
                  SUM(CASE WHEN kind='choice' THEN 1 ELSE 0 END) AS choice,
                  SUM(CASE WHEN kind='mysql_practical' THEN 1 ELSE 0 END) AS mysql_practical,
                  SUM(CASE WHEN kind='mysql_practical' AND mysql_answer_json IS NOT NULL
                            AND json_extract(mysql_answer_json,'$.plan_ready') = 1
                            AND json_array_length(mysql_answer_json,'$.steps') > 0
                           THEN 1 ELSE 0 END) AS mysql_answered,
                  SUM(CASE WHEN kind='choice' AND explanation IS NOT NULL AND explanation <> '' THEN 1 ELSE 0 END) AS explained,
                  SUM(CASE WHEN origin='ai' THEN 1 ELSE 0 END) AS ai_learned,
                  COUNT(DISTINCT CASE WHEN kind='choice' AND stem_key IS NOT NULL AND stem_key <> '' THEN stem_key END) AS unique_stems
                FROM questions
                """
            ).fetchone()
        def _i(key: str) -> int:
            return int(row[key] or 0) if row else 0
        return {
            "total": _i("total"),
            "choice": _i("choice"),
            "mysql_practical": _i("mysql_practical"),
            "mysql_answered": _i("mysql_answered"),
            "explained": _i("explained"),
            "unique_stems": _i("unique_stems"),
            "ai_learned": _i("ai_learned"),
        }

    def search(
        self,
        query: str = "",
        *,
        kind: str = "all",
        page: int = 1,
        page_size: int = 50,
        ids_only: bool = False,
    ) -> dict[str, Any]:
        """Filtered, paged query executed in SQL.

        ``kind`` is one of ``all`` / ``choice`` / ``mysql`` / ``explained``.
        Returns ``{"items", "total", "page", "page_size", "pages"}``.
        """
        where: list[str] = []
        params: list[Any] = []
        if kind == "choice":
            where.append("kind='choice'")
        elif kind == "mysql":
            where.append("kind='mysql_practical'")
        elif kind == "explained":
            where.append(
                "((kind='choice' AND explanation IS NOT NULL AND explanation <> '') OR "
                "(kind='mysql_practical' AND mysql_answer_json IS NOT NULL "
                "AND json_extract(mysql_answer_json,'$.plan_ready') = 1 "
                "AND json_array_length(mysql_answer_json,'$.steps') > 0))"
            )
        q = str(query or "").strip().lower()
        if q:
            # LIKE on the precomputed lower-cased search_text column.  Escape
            # wildcards so user input is matched literally.
            escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            where.append("search_text LIKE ? ESCAPE '\\'")
            params.append(f"%{escaped}%")
        clause = (" WHERE " + " AND ".join(where)) if where else ""
        page_size = max(1, min(int(page_size or 50), 500))
        with self.db.read() as conn:
            total = int(conn.execute(f"SELECT COUNT(*) FROM questions{clause}", params).fetchone()[0])
            pages = max(1, (total + page_size - 1) // page_size)
            page = max(1, min(int(page or 1), pages))
            if ids_only:
                rows = conn.execute(
                    f"SELECT id FROM questions{clause} ORDER BY position ASC, rowid ASC LIMIT ? OFFSET ?",
                    params + [page_size, (page - 1) * page_size],
                ).fetchall()
                items: list[Any] = [r["id"] for r in rows]
            else:
                rows = conn.execute(
                    f"SELECT * FROM questions{clause} ORDER BY position ASC, rowid ASC LIMIT ? OFFSET ?",
                    params + [page_size, (page - 1) * page_size],
                ).fetchall()
                items = [_row_to_question(r) for r in rows]
        return {"items": items, "total": total, "page": page, "page_size": page_size, "pages": pages}

    def lookup_choice(self, stem: str, options: list[str]) -> dict[str, Any] | None:
        """Find a locally learned AI answer, remapping the pick to live options."""
        key = stem_key(stem)
        if not key or not options:
            return None
        live = [(i, norm(option_body(opt))) for i, opt in enumerate(options)]
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT * FROM questions WHERE kind='choice' AND origin='ai' AND stem_key=? ORDER BY position ASC",
                (key,),
            ).fetchall()
        for row in rows:
            item = _row_to_question(row)
            target = norm(item.get("pick"))
            if not target:
                continue
            for i, body in live:
                if body == target:
                    out = copy.deepcopy(item)
                    out["answer"] = chr(65 + i)
                    out["pick"] = option_body(options[i])
                    out["option"] = options[i]
                    out["match"] = "learned-exact"
                    out["score"] = 1.0
                    return out
        return None

    # -- writes --------------------------------------------------------------
    def _next_position(self, conn: Any) -> int:
        row = conn.execute("SELECT COALESCE(MIN(position), 1) FROM questions").fetchone()
        return int(row[0] or 1) - 1

    def _insert(self, conn: Any, record: dict[str, Any], position: int, *, replace: bool = False) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        values = _question_to_row(record, position)
        values["created_at"] = record.get("created_at") or now
        values["updated_at"] = now
        if replace:
            conn.execute(_UPSERT_QUESTION_SQL, _bind(values))
        else:
            conn.execute(_INSERT_QUESTION_SQL, _bind(values))

    def _update(self, conn: Any, record: dict[str, Any], position: int | None = None) -> None:
        current = conn.execute("SELECT position, created_at FROM questions WHERE id=?", (str(record["id"]),)).fetchone()
        if current is None:
            raise KeyError(f"题目不存在: {record.get('id')}")
        values = _question_to_row(record, current["position"] if position is None else position)
        values["created_at"] = current["created_at"] or datetime.now().isoformat(timespec="seconds")
        values["updated_at"] = datetime.now().isoformat(timespec="seconds")
        conn.execute(_UPSERT_QUESTION_SQL, _bind(values))

    def replace_items(self, items: list[dict[str, Any]]) -> None:
        """Atomically replace the whole table with ``items`` in the given order."""
        with self.db.tx() as conn:
            conn.execute("DELETE FROM questions")
            for pos, item in enumerate(items):
                self._insert(conn, item, pos)
        self.save()

    def sync_choice_from_bank(self, bank: dict[str, Any]) -> None:
        """Refresh historical choice items without dropping locally learned data.

        Legacy questions are still rebuilt from the old helper artifacts on
        every sync.  MySQL practical questions and AI-answered choice variants
        are user data, so both must survive a rebuild.
        """
        choice = flatten_bank(bank)
        others = [it for it in self.items if it.get("kind") != "choice"]
        learned = [
            copy.deepcopy(it)
            for it in self.items
            if it.get("kind") == "choice" and it.get("origin") == AI_ORIGIN
        ]
        legacy_by_id = {it["id"]: it for it in choice}
        extras: list[dict[str, Any]] = []
        for item in learned:
            target = legacy_by_id.get(str(item.get("id") or ""))
            if target is None:
                extras.append(item)
            else:
                # The historical bank already contains this exact answer.
                # Keep its authoritative record and attach AI provenance.
                self._merge_ai_provenance(target, item)
        # Keep practical questions first so newly collected tasks are easy to find.
        # Learned choice entries follow practical items and precede legacy rows.
        self.replace_items(others + extras + choice)

    @staticmethod
    def _merge_ai_provenance(target: dict[str, Any], incoming: dict[str, Any]) -> bool:
        changed = False
        for field, value in (("sources", AI_SOURCE_LABEL), ("source_ids", AI_ORIGIN)):
            values = list(target.get(field) or [])
            if value not in values:
                values.append(value)
                target[field] = values
                changed = True
        tags = list(target.get("tags") or [])
        for tag in incoming.get("tags") or []:
            if tag not in tags:
                tags.append(tag)
                changed = True
        target["tags"] = tags
        if not target.get("explanation") and incoming.get("explanation"):
            target["explanation"] = incoming["explanation"]
            changed = True
        if not target.get("mnemonic") and incoming.get("mnemonic"):
            target["mnemonic"] = incoming["mnemonic"]
            changed = True
        return changed

    def record_ai_choice(self, stem: str, options: list[str], record: dict[str, Any]) -> tuple[dict[str, Any], str]:
        """Persist an AI-solved single-choice question in the visible bank.

        Returns ``(entry, action)`` where action is ``added``, ``updated``,
        ``enriched`` (merged into an existing historical entry) or ``unchanged``.
        The correct option is stored by normalized option text, not by a letter,
        because the client may shuffle A-D on a later attempt.
        """
        stem_text = str(stem or "").strip()
        if not stem_text:
            raise ValueError("题干为空，不能写入题库")
        opts: list[str] = []
        for option in options or []:
            text = str(option).strip()
            if text:
                opts.append(text)
        if len(opts) < 4:
            raise ValueError("选项不足 4 项，不能写入题库")
        key = stem_key(stem_text)
        if not key:
            raise ValueError("题干规范化后为空，不能写入题库")
        raw_pick = str(record.get("pick") or record.get("option") or "").strip()
        wanted = norm(option_body(raw_pick)) if raw_pick else ""
        idx = -1
        if wanted:
            for i, option in enumerate(opts):
                if norm(option_body(option)) == wanted:
                    idx = i
                    break
        if idx < 0 and not wanted:
            # AI's stored letter is only used when the option text matches the
            # live list; never trust an old letter after a shuffle.
            letter = str(record.get("answer") or "").strip().upper()[:1]
            if len(letter) == 1 and "A" <= letter <= "D":
                candidate = ord(letter) - 65
                if 0 <= candidate < len(opts) and norm(option_body(opts[candidate])):
                    idx = candidate
        if idx < 0 or not wanted:
            raise ValueError("AI 答案无法对应到有效选项，不能写入题库")
        pick = option_body(opts[idx])
        answer = chr(65 + idx)
        qid = _choice_id(key, pick)
        confidence: float | None = None
        try:
            if record.get("confidence") is not None:
                confidence = float(record["confidence"])
        except (TypeError, ValueError):
            confidence = None
        fresh: dict[str, Any] = {
            "id": qid,
            "kind": "choice",
            "type_label": "单选",
            "title": stem_text,
            "stem": stem_text,
            "stem_key": key,
            "options": opts,
            "answer": answer,
            "pick": pick,
            "explanation": str(record.get("explanation") or "").strip(),
            "mnemonic": str(record.get("mnemonic") or "").strip(),
            "sources": [AI_SOURCE_LABEL],
            "source_ids": [AI_ORIGIN],
            "tags": ["AI 补充"],
            "origin": AI_ORIGIN,
            "model": str(record.get("model") or "").strip(),
            "confidence": confidence,
            "ai_solved_at": str(record.get("solved_at") or ""),
            "ai_latency_ms": record.get("latency_ms"),
        }
        now = datetime.now().isoformat(timespec="seconds")
        with self.db.tx() as conn:
            existing = self.get(qid)
            if existing is None:
                fresh["first_learned_at"] = now
                fresh["learned_at"] = now
                # Learned choice entries follow practical items and precede legacy rows.
                row = conn.execute(
                    "SELECT COALESCE(MAX(position), -1) FROM questions WHERE kind='mysql_practical'"
                ).fetchone()
                pos = int(row[0]) + 1 if row and row[0] is not None else 0
                conn.execute("UPDATE questions SET position = position + 1 WHERE position >= ?", (pos,))
                self._insert(conn, fresh, pos)
                action = "added"
            elif existing.get("origin") != AI_ORIGIN:
                changed = self._merge_ai_provenance(existing, fresh)
                if changed:
                    self._update(conn, existing)
                action = "enriched" if changed else "unchanged"
            else:
                merged = copy.deepcopy(existing)
                merged.update(fresh)
                merged["id"] = qid
                merged["first_learned_at"] = existing.get("first_learned_at") or existing.get("learned_at") or now
                merged["sources"] = list(dict.fromkeys(list(existing.get("sources") or []) + fresh["sources"]))
                merged["source_ids"] = list(dict.fromkeys(list(existing.get("source_ids") or []) + fresh["source_ids"]))
                merged["tags"] = list(dict.fromkeys(list(existing.get("tags") or []) + fresh["tags"]))
                changed = any(existing.get(field) != merged.get(field) for field in fresh)
                if changed:
                    merged["learned_at"] = now
                    self._update(conn, merged)
                    action = "updated"
                else:
                    merged = existing
                    action = "unchanged"
            result = copy.deepcopy(merged if existing is not None else fresh)
        if action != "unchanged":
            self.save()
        return result, action

    def upsert(self, item: dict[str, Any]) -> dict[str, Any]:
        if item.get("kind") == "mysql_practical":
            sig = _practical_signature(item)
            existing_items = self.items
            for existing in existing_items:
                if existing.get("kind") == "mysql_practical" and _practical_signature(existing) == sig:
                    merged = dict(item)
                    merged["id"] = existing.get("id")
                    merged["sources"] = list(dict.fromkeys((existing.get("sources") or []) + (item.get("sources") or [])))
                    if existing.get("collected_at") and not merged.get("first_collected_at"):
                        merged["first_collected_at"] = existing.get("first_collected_at") or existing.get("collected_at")
                    # A re-read of the same practical question supplies fresh
                    # stem/tasks but not the saved answer.  Keep the cached
                    # AI solution (markdown + executable steps) for offline
                    # reuse, just like a choice question keeps its answer.
                    if merged.get("mysql_answer") is None and existing.get("mysql_answer") is not None:
                        merged["mysql_answer"] = existing.get("mysql_answer")
                    with self.db.tx() as conn:
                        # A re-collected question is the most recent one: move it
                        # to the front instead of leaving it buried at its old index.
                        conn.execute("UPDATE questions SET position = position + 1 WHERE id <> ?", (merged["id"],))
                        self._update(conn, merged, 0)
                    self.save()
                    return merged
        now = datetime.now().isoformat(timespec="seconds")
        record = dict(item)
        record.setdefault("created_at", now)
        with self.db.tx() as conn:
            conn.execute("UPDATE questions SET position = position + 1")
            if self.get(str(record.get("id"))) is not None:
                self._update(conn, record, 0)
            else:
                self._insert(conn, record, 0)
        self.save()
        return record

    # -- editing / deletion (v1.5.0) -----------------------------------------
    _EDITABLE_FIELDS = {
        "title", "stem", "intro", "explanation", "mnemonic", "answer", "pick",
        "options", "tasks", "tags", "sources", "model", "confidence",
    }

    def update_question(self, qid: str, patch: dict[str, Any]) -> dict[str, Any]:
        """Edit a stored question in place.

        Choice questions: ``stem/title``, ``options``, ``answer`` (letter),
        ``explanation``, ``mnemonic``, ``tags`` are editable; changing the
        answer letter re-derives ``pick`` and the question id is kept stable so
        learning history is preserved.
        """
        if not isinstance(patch, dict):
            raise ValueError("修改内容必须是对象")
        with self.db.tx() as conn:
            current = self.get(qid)
            if current is None:
                raise KeyError(f"题目不存在: {qid}")
            updated = copy.deepcopy(current)
            for field in ("title", "stem", "intro", "explanation", "mnemonic", "model"):
                if field in patch and patch[field] is not None:
                    updated[field] = str(patch[field]).strip()
            if "title" in patch and "stem" not in patch:
                updated["stem"] = updated.get("title") or updated.get("stem")
            if "stem" in patch and "title" not in patch and updated.get("kind") == "choice":
                updated["title"] = updated.get("stem")
            if "tags" in patch and isinstance(patch["tags"], list):
                updated["tags"] = [str(t).strip() for t in patch["tags"] if str(t).strip()]
            if updated.get("kind") == "choice":
                options = updated.get("options") or []
                if "options" in patch and isinstance(patch["options"], list):
                    options = [str(o).strip() for o in patch["options"] if str(o).strip()]
                    if len(options) < 2:
                        raise ValueError("选项至少需要 2 项")
                    updated["options"] = options
                answer = str(updated.get("answer") or "").strip().upper()
                if "answer" in patch and patch["answer"] is not None:
                    answer = str(patch["answer"]).strip().upper()
                # Accept either a letter (A-D) or the full text of an option.
                if len(answer) == 1 and "A" <= answer <= "Z":
                    idx = ord(answer) - 65
                    if idx < 0 or idx >= len(options):
                        raise ValueError(f"答案 {answer} 超出选项范围（共 {len(options)} 项）")
                    updated["answer"] = answer
                    updated["pick"] = option_body(options[idx])
                else:
                    target = norm(option_body(answer))
                    idx = next((i for i, o in enumerate(options) if norm(option_body(o)) == target), -1)
                    if idx < 0:
                        raise ValueError("答案文本不在选项列表中")
                    updated["answer"] = chr(65 + idx)
                    updated["pick"] = option_body(options[idx])
                if "explanation" in patch or "mnemonic" in patch or "stem" in patch or "options" in patch or "answer" in patch:
                    updated["edited_at"] = datetime.now().isoformat(timespec="seconds")
            elif updated.get("kind") == "mysql_practical":
                if "tasks" in patch and isinstance(patch["tasks"], list):
                    tasks = []
                    for t in patch["tasks"]:
                        if isinstance(t, dict) and str(t.get("text") or "").strip():
                            tasks.append({"no": int(t.get("no") or len(tasks) + 1), "text": str(t["text"]).strip()})
                    if not tasks:
                        raise ValueError("MySQL 实操题至少需要 1 项任务")
                    updated["tasks"] = tasks
                updated["edited_at"] = datetime.now().isoformat(timespec="seconds")
            self._update(conn, updated)
        self.save()
        return self.get(qid) or updated

    def delete(self, qid: str) -> bool:
        """Delete one question by id.  Returns True if a row was removed."""
        with self.db.tx() as conn:
            cur = conn.execute("DELETE FROM questions WHERE id=?", (str(qid),))
            deleted = cur.rowcount > 0
        if deleted:
            self.save()
        return deleted

    def delete_many(self, ids: Iterable[str]) -> int:
        wanted = list(dict.fromkeys(str(i) for i in ids if i))
        if not wanted:
            return 0
        marks = ",".join("?" for _ in wanted)
        with self.db.tx() as conn:
            cur = conn.execute(f"DELETE FROM questions WHERE id IN ({marks})", wanted)
            count = int(cur.rowcount or 0)
        if count:
            self.save()
        return count

    def export_items(self, *, kind: str = "all", ids: Iterable[str] | None = None) -> list[dict[str, Any]]:
        if ids is not None:
            return self.get_many(ids)
        if kind == "all":
            return self.items
        with self.db.read() as conn:
            if kind == "choice":
                rows = conn.execute("SELECT * FROM questions WHERE kind='choice' ORDER BY position ASC").fetchall()
            elif kind == "mysql":
                rows = conn.execute("SELECT * FROM questions WHERE kind='mysql_practical' ORDER BY position ASC").fetchall()
            else:
                rows = conn.execute("SELECT * FROM questions ORDER BY position ASC").fetchall()
        return [_row_to_question(r) for r in rows]

    def import_items(self, items: list[dict[str, Any]], *, replace: bool = False) -> dict[str, int]:
        """Import question records (e.g. from an exported JSON backup).

        By default merges by id (existing rows are updated); ``replace=True``
        swaps the whole table atomically.
        """
        clean = [it for it in items if isinstance(it, dict) and it.get("id")]
        if replace:
            self.replace_items(clean)
            return {"imported": len(clean), "total": self.count()}
        with self.db.tx() as conn:
            existing = {r["id"]: int(r["position"]) for r in conn.execute("SELECT id, position FROM questions")}
            next_pos = min(existing.values(), default=1) - 1
            for item in clean:
                if item["id"] in existing:
                    self._update(conn, item)
                else:
                    self._insert(conn, item, next_pos)
                    existing[item["id"]] = next_pos
                    next_pos -= 1
        self.save()
        return {"imported": len(clean), "total": self.count()}
