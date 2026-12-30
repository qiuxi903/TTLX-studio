"""SQLite storage layer for TTLX Studio (v1.5.0+).

All durable learning data lives in one SQLite database ``data/ttlx.db``:

* ``questions``      – flat question bank (choice + MySQL practical), one row per question
* ``bank_papers``    – legacy paper metadata (no question payloads)
* ``bank_entries``   – legacy lookup index (stem_key -> answer) + alternate variants
* ``ai_cache``       – only cache entries that could not be attached to a question
* ``runs``           – index of run directories (reports/logs stay as files)
* ``meta``           – schema version, timestamps, migration info

Old JSON files (``questions.json`` / ``bank.json`` / ``ai_cache.json``) are
migrated once into SQLite, copied to a timestamped backup folder first and then
kept untouched as read-only archives.  Nothing in this module deletes them.

Writes use explicit transactions and WAL journaling so a crash can never leave
a half-written question bank behind.  The schema is versioned via
``PRAGMA user_version`` for future migrations.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Iterator

from .paths import data_dir

SCHEMA_VERSION = 2
DB_FILENAME = "ttlx.db"
BACKUP_KEEP = 10

# Columns of ``questions`` that are stored as real SQL columns.  Everything
# else in a question record is preserved verbatim inside ``extra_json``.
_QUESTION_COLUMNS: dict[str, str] = {
    "id": "TEXT PRIMARY KEY",
    "kind": "TEXT NOT NULL DEFAULT 'choice'",
    "origin": "TEXT",
    "type_label": "TEXT",
    "title": "TEXT",
    "stem": "TEXT",
    "stem_key": "TEXT",
    "intro": "TEXT",
    "options_json": "TEXT",
    "answer": "TEXT",
    "pick": "TEXT",
    "explanation": "TEXT",
    "mnemonic": "TEXT",
    "sources_json": "TEXT",
    "source_ids_json": "TEXT",
    "tags_json": "TEXT",
    "database": "TEXT",
    "answer_folder": "TEXT",
    "client": "TEXT",
    "collected_at": "TEXT",
    "first_collected_at": "TEXT",
    "mysql_answer_json": "TEXT",
    "tasks_json": "TEXT",
    "guide_available": "INTEGER",
    "model": "TEXT",
    "confidence": "REAL",
    "ai_solved_at": "TEXT",
    "ai_latency_ms": "INTEGER",
    "learned_at": "TEXT",
    "first_learned_at": "TEXT",
    "search_text": "TEXT NOT NULL DEFAULT ''",
    "position": "INTEGER NOT NULL DEFAULT 0",
    "created_at": "TEXT",
    "updated_at": "TEXT",
    "extra_json": "TEXT NOT NULL DEFAULT '{}'",
}

_JSON_QUESTION_FIELDS = ("options", "sources", "source_ids", "tags", "mysql_answer", "tasks")

_QUESTION_INDEXES = (
    "CREATE INDEX IF NOT EXISTS idx_questions_kind ON questions(kind)",
    "CREATE INDEX IF NOT EXISTS idx_questions_origin ON questions(origin)",
    "CREATE INDEX IF NOT EXISTS idx_questions_stem_key ON questions(stem_key)",
    "CREATE INDEX IF NOT EXISTS idx_questions_position ON questions(position)",
    "CREATE INDEX IF NOT EXISTS idx_questions_collected_at ON questions(collected_at)",
)


def db_path() -> Path:
    """Location of the SQLite database inside the active data directory."""
    return data_dir() / DB_FILENAME


def backups_dir(db_or_path: "Database | Path | str | None" = None) -> Path:
    """Backups live next to the database they belong to (``<db dir>/backups``)."""
    if isinstance(db_or_path, Database):
        return Path(db_or_path.path).parent / "backups"
    if db_or_path is not None:
        p = Path(db_or_path)
        return (p.parent if p.suffix.lower() in (".db", ".sqlite", ".sqlite3") else p) / "backups"
    return db_path().parent / "backups"


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _stamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def _json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _json_loads(text: Any, default: Any = None) -> Any:
    if text is None or text == "":
        return default
    try:
        return json.loads(text)
    except Exception:
        return default


def _search_text(record: dict[str, Any]) -> str:
    """Lower-cased haystack used by the bank search box."""
    parts: list[str] = []
    for key in ("title", "stem", "intro", "explanation", "mnemonic", "answer", "pick", "database", "answer_folder"):
        val = record.get(key)
        if val:
            parts.append(str(val))
    for key in ("options", "sources", "tags"):
        for item in record.get(key) or []:
            if isinstance(item, str):
                parts.append(item)
    for task in record.get("tasks") or []:
        if isinstance(task, dict) and task.get("text"):
            parts.append(str(task["text"]))
    return "\n".join(parts).lower()


def _row_to_question(row: sqlite3.Row) -> dict[str, Any]:
    """Reconstruct the original dict shape from a ``questions`` row."""
    rec: dict[str, Any] = {}
    extra = _json_loads(row["extra_json"], {}) or {}
    if isinstance(extra, dict):
        rec.update(extra)
    for field, column in (
        ("id", "id"), ("kind", "kind"), ("origin", "origin"), ("type_label", "type_label"),
        ("title", "title"), ("stem", "stem"), ("stem_key", "stem_key"), ("intro", "intro"),
        ("answer", "answer"), ("pick", "pick"), ("explanation", "explanation"), ("mnemonic", "mnemonic"),
        ("database", "database"), ("answer_folder", "answer_folder"), ("client", "client"),
        ("collected_at", "collected_at"), ("first_collected_at", "first_collected_at"),
        ("model", "model"), ("ai_solved_at", "ai_solved_at"), ("learned_at", "learned_at"),
        ("first_learned_at", "first_learned_at"),
    ):
        value = row[column]
        if value is not None:
            rec[field] = value
    for field, column in (
        ("options", "options_json"), ("sources", "sources_json"), ("source_ids", "source_ids_json"),
        ("tags", "tags_json"), ("mysql_answer", "mysql_answer_json"), ("tasks", "tasks_json"),
    ):
        if row[column] is not None:
            rec[field] = _json_loads(row[column], [] if field in ("options", "sources", "source_ids", "tags", "tasks") else None)
    if row["guide_available"] is not None:
        rec["guide_available"] = bool(row["guide_available"])
    if row["confidence"] is not None:
        rec["confidence"] = row["confidence"]
    if row["ai_latency_ms"] is not None:
        rec["ai_latency_ms"] = row["ai_latency_ms"]
    # Preserve the historic key order loosely: identity fields first.
    ordered: dict[str, Any] = {}
    for key in ("id", "kind", "type_label", "title", "stem", "stem_key"):
        if key in rec:
            ordered[key] = rec.pop(key)
    ordered.update(rec)
    return ordered


def _question_to_row(record: dict[str, Any], position: int) -> tuple[Any, ...]:
    known = set(_QUESTION_COLUMNS) - {"search_text", "position", "created_at", "updated_at", "extra_json"}
    extra = {k: v for k, v in record.items() if k not in known}
    values: dict[str, Any] = {
        "id": str(record.get("id") or ""),
        "kind": str(record.get("kind") or "choice"),
        "origin": record.get("origin"),
        "type_label": record.get("type_label"),
        "title": record.get("title"),
        "stem": record.get("stem"),
        "stem_key": record.get("stem_key"),
        "intro": record.get("intro"),
        "options_json": _json_dumps(record.get("options")) if record.get("options") is not None else None,
        "answer": record.get("answer"),
        "pick": record.get("pick"),
        "explanation": record.get("explanation"),
        "mnemonic": record.get("mnemonic"),
        "sources_json": _json_dumps(record.get("sources")) if record.get("sources") is not None else None,
        "source_ids_json": _json_dumps(record.get("source_ids")) if record.get("source_ids") is not None else None,
        "tags_json": _json_dumps(record.get("tags")) if record.get("tags") is not None else None,
        "database": record.get("database"),
        "answer_folder": record.get("answer_folder"),
        "client": record.get("client"),
        "collected_at": record.get("collected_at"),
        "first_collected_at": record.get("first_collected_at"),
        "mysql_answer_json": _json_dumps(record.get("mysql_answer")) if record.get("mysql_answer") is not None else None,
        "tasks_json": _json_dumps(record.get("tasks")) if record.get("tasks") is not None else None,
        "guide_available": (1 if record.get("guide_available") else 0) if "guide_available" in record else None,
        "model": record.get("model"),
        "confidence": record.get("confidence"),
        "ai_solved_at": record.get("ai_solved_at"),
        "ai_latency_ms": record.get("ai_latency_ms"),
        "learned_at": record.get("learned_at"),
        "first_learned_at": record.get("first_learned_at"),
        "search_text": _search_text(record),
        "position": int(position),
        "extra_json": _json_dumps(extra),
    }
    return values


_UPSERT_QUESTION_SQL = (
    "INSERT INTO questions (" + ", ".join(_QUESTION_COLUMNS) + ") VALUES ("
    + ", ".join("?" for _ in _QUESTION_COLUMNS) + ") "
    + "ON CONFLICT(id) DO UPDATE SET "
    + ", ".join(f"{c}=excluded.{c}" for c in _QUESTION_COLUMNS if c not in ("id", "created_at"))
)

_INSERT_QUESTION_SQL = (
    "INSERT INTO questions (" + ", ".join(_QUESTION_COLUMNS) + ") VALUES ("
    + ", ".join("?" for _ in _QUESTION_COLUMNS) + ")"
)


def _bind(values: dict[str, Any]) -> tuple[Any, ...]:
    return tuple(values.get(column) for column in _QUESTION_COLUMNS)


# --------------------------------------------------------------------------- schema

_SCHEMA_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS meta (
        key TEXT PRIMARY KEY,
        value TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS questions (
        id TEXT PRIMARY KEY,
        kind TEXT NOT NULL DEFAULT 'choice',
        origin TEXT,
        type_label TEXT,
        title TEXT,
        stem TEXT,
        stem_key TEXT,
        intro TEXT,
        options_json TEXT,
        answer TEXT,
        pick TEXT,
        explanation TEXT,
        mnemonic TEXT,
        sources_json TEXT,
        source_ids_json TEXT,
        tags_json TEXT,
        database TEXT,
        answer_folder TEXT,
        client TEXT,
        collected_at TEXT,
        first_collected_at TEXT,
        mysql_answer_json TEXT,
        tasks_json TEXT,
        guide_available INTEGER,
        model TEXT,
        confidence REAL,
        ai_solved_at TEXT,
        ai_latency_ms INTEGER,
        learned_at TEXT,
        first_learned_at TEXT,
        search_text TEXT NOT NULL DEFAULT '',
        position INTEGER NOT NULL DEFAULT 0,
        created_at TEXT,
        updated_at TEXT,
        extra_json TEXT NOT NULL DEFAULT '{}'
    )
    """,
    *_QUESTION_INDEXES,
    """
    CREATE TABLE IF NOT EXISTS bank_papers (
        id TEXT PRIMARY KEY,
        position INTEGER NOT NULL DEFAULT 0,
        data_json TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS bank_entries (
        stem_key TEXT NOT NULL,
        variant TEXT NOT NULL DEFAULT 'primary',
        paper_id TEXT,
        q INTEGER,
        answer TEXT,
        pick TEXT,
        explanation TEXT,
        mnemonic TEXT,
        stem TEXT,
        data_json TEXT NOT NULL,
        PRIMARY KEY (stem_key, variant)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_bank_entries_paper ON bank_entries(paper_id)",
    """
    CREATE TABLE IF NOT EXISTS bank_meta (
        key TEXT PRIMARY KEY,
        value TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS ai_cache (
        cache_key TEXT PRIMARY KEY,
        data_json TEXT NOT NULL,
        updated_at TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS runs (
        run_id TEXT PRIMARY KEY,
        created_at TEXT,
        updated_at TEXT,
        status TEXT,
        total INTEGER,
        mode TEXT,
        message TEXT,
        has_report INTEGER NOT NULL DEFAULT 0,
        data_json TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS ai_calls (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        call_id TEXT UNIQUE,
        started_at TEXT,
        finished_at TEXT,
        site_id TEXT,
        site_name TEXT,
        model TEXT,
        purpose TEXT,
        status TEXT,
        error TEXT,
        latency_ms INTEGER NOT NULL DEFAULT 0,
        first_token_ms INTEGER,
        prompt_tokens INTEGER NOT NULL DEFAULT 0,
        completion_tokens INTEGER NOT NULL DEFAULT 0,
        reasoning_tokens INTEGER NOT NULL DEFAULT 0,
        total_tokens INTEGER NOT NULL DEFAULT 0,
        cost REAL NOT NULL DEFAULT 0,
        usage_estimated INTEGER NOT NULL DEFAULT 0,
        reasoning_text TEXT NOT NULL DEFAULT '',
        content_text TEXT NOT NULL DEFAULT '',
        request_preview TEXT NOT NULL DEFAULT ''
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_ai_calls_started ON ai_calls(started_at DESC)",
)


class Database:
    """Thin, thread-safe owner of the SQLite connection and schema."""

    def __init__(self, path: Path | str | None = None):
        self.path = Path(path) if path else db_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn: sqlite3.Connection | None = None

    # -- connection ---------------------------------------------------------
    def connect(self) -> sqlite3.Connection:
        with self._lock:
            if self._conn is None:
                conn = sqlite3.connect(str(self.path), timeout=15.0, check_same_thread=False)
                conn.row_factory = sqlite3.Row
                try:
                    conn.execute("PRAGMA journal_mode=WAL")
                    conn.execute("PRAGMA synchronous=NORMAL")
                    conn.execute("PRAGMA foreign_keys=ON")
                    conn.execute("PRAGMA busy_timeout=15000")
                except sqlite3.DatabaseError:
                    pass
                self._conn = conn
                self._ensure_schema(conn)
            return self._conn

    def _ensure_schema(self, conn: sqlite3.Connection) -> None:
        conn.execute("BEGIN")
        try:
            for stmt in _SCHEMA_STATEMENTS:
                conn.execute(stmt)
            current = int(conn.execute("PRAGMA user_version").fetchone()[0] or 0)
            if current < SCHEMA_VERSION:
                conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            self._set_meta(conn, "schema_version", str(SCHEMA_VERSION))
            conn.commit()
        except Exception:
            conn.rollback()
            raise

    def checkpoint(self) -> None:
        """Fold the WAL into the main database file (so backups/copies are complete)."""
        try:
            with self.read() as conn:
                conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        except Exception:
            pass

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                try:
                    self._conn.close()
                except Exception:
                    pass
                self._conn = None

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        """Serialized write transaction; rolls back on any exception."""
        with self._lock:
            conn = self.connect()
            try:
                conn.execute("BEGIN IMMEDIATE")
                yield conn
                conn.commit()
            except Exception:
                try:
                    conn.rollback()
                except Exception:
                    pass
                raise

    @contextmanager
    def read(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            yield self.connect()

    # -- meta ---------------------------------------------------------------
    @staticmethod
    def _set_meta(conn: sqlite3.Connection, key: str, value: str) -> None:
        conn.execute(
            "INSERT INTO meta(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )

    def set_meta(self, key: str, value: str) -> None:
        with self.tx() as conn:
            self._set_meta(conn, key, value)

    def get_meta(self, key: str, default: str | None = None) -> str | None:
        with self.read() as conn:
            row = conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
            return row["value"] if row else default

    # -- integrity / backup -------------------------------------------------
    def integrity_ok(self) -> bool:
        try:
            with self.read() as conn:
                row = conn.execute("PRAGMA quick_check").fetchone()
                return bool(row) and str(row[0]).lower() == "ok"
        except Exception:
            return False

    def backup_to(self, target: Path | str) -> Path:
        """Write a consistent SQLite snapshot to ``target`` (atomic replace)."""
        target = Path(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(target.name + ".tmp")
        with self._lock:
            conn = self.connect()
            dst = sqlite3.connect(str(tmp))
            try:
                conn.backup(dst)
            finally:
                dst.close()
        os.replace(tmp, target)
        return target

    def auto_backup(self, *, keep: int = BACKUP_KEEP, min_interval_seconds: int = 0) -> Path | None:
        """Daily rolling backup into ``data/backups/ttlx-<stamp>.db``."""
        folder = backups_dir(self)
        folder.mkdir(parents=True, exist_ok=True)
        latest = sorted(folder.glob("ttlx-*.db"))
        if latest and min_interval_seconds > 0:
            try:
                age = datetime.now().timestamp() - latest[-1].stat().st_mtime
                if age < min_interval_seconds:
                    return None
            except OSError:
                pass
        target = folder / f"ttlx-{_stamp()}.db"
        self.backup_to(target)
        for old in sorted(folder.glob("ttlx-*.db"))[:-keep]:
            try:
                old.unlink()
            except OSError:
                pass
        return target


# --------------------------------------------------------------------------- JSON -> SQLite migration

def _read_json_file(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _backup_legacy_json(data: Path, names: Iterable[str]) -> Path | None:
    """Copy legacy JSON files into a timestamped backup folder (never deletes)."""
    existing = [data / n for n in names if (data / n).is_file()]
    if not existing:
        return None
    folder = data / f"backup-json-pre-sqlite-{_stamp()}"
    folder.mkdir(parents=True, exist_ok=True)
    for src in existing:
        shutil.copy2(src, folder / src.name)
    return folder


def _legacy_questions_items(raw: Any) -> list[dict[str, Any]]:
    if isinstance(raw, dict) and isinstance(raw.get("items"), list):
        return [it for it in raw["items"] if isinstance(it, dict) and it.get("id")]
    return []


def _legacy_cache_dict(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        # AICache stores {stem_key: record}; tolerate the wrapped shape too.
        if "items" in raw and isinstance(raw["items"], list):
            out: dict[str, Any] = {}
            for it in raw["items"]:
                if isinstance(it, dict) and it.get("stem_key"):
                    out[str(it["stem_key"])] = it
            return out
        return {str(k): v for k, v in raw.items() if isinstance(v, dict)}
    return {}


def _legacy_bank_parts(raw: Any) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any], list[dict[str, Any]]]:
    if not isinstance(raw, dict):
        return {}, [], {}, []
    meta = {k: v for k, v in raw.items() if k not in ("papers", "index", "conflicts")}
    papers = [p for p in (raw.get("papers") or []) if isinstance(p, dict)]
    index = raw.get("index") if isinstance(raw.get("index"), dict) else {}
    conflicts = [c for c in (raw.get("conflicts") or []) if isinstance(c, dict)]
    return meta, papers, index, conflicts


class MigrationReport(dict):
    """Result of :func:`migrate_legacy_json` (dict for JSON serialisation)."""


def migrate_legacy_json(db: Database, data: Path | None = None) -> MigrationReport:
    """Import legacy JSON files into SQLite exactly once.

    * Backs up every legacy JSON file into ``data/backup-json-pre-sqlite-<stamp>/``.
    * Imports inside a single transaction.
    * Verifies counts before committing; any mismatch rolls back.
    * Leaves the original JSON files in place untouched (read-only archive).
    * Idempotent: returns ``{"migrated": False, ...}`` when already done.
    """
    data = Path(data) if data else data_dir()
    report = MigrationReport(migrated=False, imported={}, backup=None, verified=False)
    marker = db.get_meta("legacy_json_migrated")
    if marker:
        report["already_migrated"] = True
        report["migrated_at"] = marker
        return report
    names = ("questions.json", "bank.json", "ai_cache.json")
    present = [n for n in names if (data / n).is_file()]
    if not present:
        # Fresh install: mark as migrated so we never re-check old files later.
        db.set_meta("legacy_json_migrated", _now())
        report["fresh"] = True
        report["verified"] = True
        return report

    backup = _backup_legacy_json(data, names)
    report["backup"] = str(backup) if backup else None

    q_path = data / "questions.json"
    q_items: list[dict[str, Any]] = []
    q_raw: Any = None
    if q_path.is_file():
        try:
            q_raw = _read_json_file(q_path)
            q_items = _legacy_questions_items(q_raw)
        except Exception as exc:
            report["questions_error"] = f"questions.json 无法解析：{exc}"
    bank_raw: Any = None
    b_path = data / "bank.json"
    if b_path.is_file():
        try:
            bank_raw = _read_json_file(b_path)
        except Exception as exc:
            report["bank_error"] = f"bank.json 无法解析：{exc}"
    cache_raw: Any = None
    c_path = data / "ai_cache.json"
    if c_path.is_file():
        try:
            cache_raw = _read_json_file(c_path)
        except Exception as exc:
            report["cache_error"] = f"ai_cache.json 无法解析：{exc}"

    bank_meta, bank_papers, bank_index, bank_conflicts = _legacy_bank_parts(bank_raw)
    cache = _legacy_cache_dict(cache_raw)

    # --- merge cache into questions --------------------------------------
    # Every cache record that carries stem+options is folded into the question
    # bank (or matched to an existing learned question); only un-attachable
    # records stay in the ai_cache table as a compatibility fallback.
    merged_questions = [dict(it) for it in q_items]
    by_key: dict[tuple[str, str], int] = {}
    for i, it in enumerate(merged_questions):
        if it.get("kind") == "choice" and it.get("origin") == "ai" and it.get("stem_key"):
            by_key[(str(it["stem_key"]), str(it.get("pick") or ""))] = i
    cache_added = 0
    cache_updated = 0
    leftover_cache: dict[str, Any] = {}
    for key, rec in cache.items():
        stem = str(rec.get("stem") or "").strip()
        options = rec.get("options")
        pick = str(rec.get("pick") or "").strip()
        if not stem or not isinstance(options, list) or len(options) < 4 or not pick:
            leftover_cache[key] = rec
            continue
        # Match on the canonical stem key derived from the cache's own stem;
        # arbitrary/legacy keys must not collide with an unrelated question.
        try:
            from .normalize import stem_key as _stem_key
            skey = _stem_key(stem) or str(rec.get("stem_key") or "") or key
        except Exception:
            skey = str(rec.get("stem_key") or "") or key
        slot = by_key.get((skey, pick))
        if slot is not None:
            existing = merged_questions[slot]
            # Only fill fields the bank is missing; never overwrite a model,
            # answer or explanation that already exists on the question.
            changed = False
            for field in ("explanation", "mnemonic"):
                if not existing.get(field) and rec.get(field):
                    existing[field] = rec.get(field)
                    changed = True
            if changed:
                cache_updated += 1
            continue
        # Build a question record from the cache entry.
        opts = [str(o) for o in options]
        pick_body = pick
        answer_letter = str(rec.get("answer") or "").upper()[:1]
        if not answer_letter:
            for i, o in enumerate(opts):
                if pick_body and pick_body in o:
                    answer_letter = chr(65 + i)
                    break
        import hashlib as _hashlib
        from .normalize import norm as _norm
        qid = "choice-" + _hashlib.sha1((skey + "|" + _norm(pick_body)).encode("utf-8")).hexdigest()[:12]
        if any(it.get("id") == qid for it in merged_questions):
            leftover_cache[key] = rec
            continue
        merged_questions.append({
            "id": qid, "kind": "choice", "type_label": "单选", "title": stem, "stem": stem,
            "stem_key": skey, "options": opts, "answer": answer_letter or "A", "pick": pick_body,
            "explanation": rec.get("explanation") or "", "mnemonic": rec.get("mnemonic") or "",
            "sources": ["AI 智能解题"], "source_ids": ["ai"], "tags": ["AI 补充"], "origin": "ai",
            "model": rec.get("model") or "", "confidence": rec.get("confidence"),
            "learned_at": rec.get("solved_at") or _now(), "first_learned_at": rec.get("solved_at") or _now(),
            "ai_solved_at": rec.get("solved_at"), "ai_latency_ms": rec.get("latency_ms"),
        })
        by_key[(skey, pick_body)] = len(merged_questions) - 1
        cache_added += 1

    # --- transaction -------------------------------------------------------
    now = _now()
    with db.tx() as conn:
        # Questions: preserve list order as position.
        existing_ids = {r["id"] for r in conn.execute("SELECT id FROM questions")}
        pos = 0
        for it in merged_questions:
            values = _question_to_row(it, pos)
            values["created_at"] = now
            values["updated_at"] = now
            if values["id"] in existing_ids:
                conn.execute(_UPSERT_QUESTION_SQL, _bind(values))
            else:
                conn.execute(_INSERT_QUESTION_SQL, _bind(values))
            pos += 1
        # Bank
        for i, paper in enumerate(bank_papers):
            pid = str(paper.get("id") or f"paper-{i}")
            conn.execute(
                "INSERT INTO bank_papers(id, position, data_json) VALUES (?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET position=excluded.position, data_json=excluded.data_json",
                (pid, i, _json_dumps(paper)),
            )
        def _entry(stem_key_value: str, variant: str, entry: dict[str, Any]) -> None:
            conn.execute(
                "INSERT INTO bank_entries(stem_key, variant, paper_id, q, answer, pick, explanation, mnemonic, stem, data_json) "
                "VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT(stem_key, variant) DO UPDATE SET "
                "paper_id=excluded.paper_id, q=excluded.q, answer=excluded.answer, pick=excluded.pick, "
                "explanation=excluded.explanation, mnemonic=excluded.mnemonic, stem=excluded.stem, data_json=excluded.data_json",
                (
                    stem_key_value, variant, entry.get("paper_id"), entry.get("q"), entry.get("answer"),
                    entry.get("pick"), entry.get("explanation"), entry.get("mnemonic"), entry.get("stem"),
                    _json_dumps(entry),
                ),
            )
        for skey, entry in bank_index.items():
            if isinstance(entry, dict):
                _entry(str(skey), "primary", entry)
        for c in bank_conflicts:
            other = c.get("other")
            if isinstance(other, dict):
                skey = str(c.get("stem_key") or other.get("stem_key") or "")
                if skey:
                    _entry(skey, "alt:" + str(other.get("paper_id") or "") + ":" + str(other.get("q") or ""), other)
        for k, v in bank_meta.items():
            conn.execute(
                "INSERT INTO bank_meta(key, value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (str(k), _json_dumps(v)),
            )
        for key, rec in leftover_cache.items():
            conn.execute(
                "INSERT INTO ai_cache(cache_key, data_json, updated_at) VALUES (?,?,?) "
                "ON CONFLICT(cache_key) DO UPDATE SET data_json=excluded.data_json, updated_at=excluded.updated_at",
                (key, _json_dumps(rec), now),
            )
        # --- verification inside the same transaction ----------------------
        db_count = conn.execute("SELECT COUNT(*) FROM questions").fetchone()[0]
        choice_count = conn.execute("SELECT COUNT(*) FROM questions WHERE kind='choice'").fetchone()[0]
        mysql_count = conn.execute("SELECT COUNT(*) FROM questions WHERE kind='mysql_practical'").fetchone()[0]
        ai_count = conn.execute("SELECT COUNT(*) FROM questions WHERE origin='ai'").fetchone()[0]
        bank_count = conn.execute("SELECT COUNT(*) FROM bank_entries").fetchone()[0]
        cache_count = conn.execute("SELECT COUNT(*) FROM ai_cache").fetchone()[0]
        expected_questions = len(merged_questions)
        ok = (
            db_count == expected_questions
            and choice_count + mysql_count == db_count
            and bank_count >= len(bank_index) + len(bank_conflicts)
            and cache_count == len(leftover_cache)
        )
        if not ok:
            raise RuntimeError(
                f"迁移校验失败：questions {db_count}/{expected_questions}，"
                f"choice {choice_count}，mysql {mysql_count}，bank {bank_count}，cache {cache_count}/{len(leftover_cache)}"
            )
        # Record the migration only in this same transaction so a rollback
        # leaves no marker behind and the next start retries cleanly.
        db._set_meta(conn, "legacy_json_migrated", now)
        db._set_meta(conn, "legacy_json_backup", str(backup) if backup else "")
        report.update({
            "migrated": True, "verified": True, "migrated_at": now,
            "imported": {
                "questions": db_count, "choice": choice_count, "mysql_practical": mysql_count,
                "ai_learned": ai_count, "bank_entries": bank_count, "bank_papers": len(bank_papers),
                "cache_merged_added": cache_added, "cache_merged_updated": cache_updated,
                "cache_leftover": cache_count,
            },
        })
    db.checkpoint()
    return report


# --------------------------------------------------------------------------- backups / export / restore

def create_backup(db: Database, label: str = "manual") -> Path:
    folder = backups_dir(db)
    folder.mkdir(parents=True, exist_ok=True)
    safe = "".join(c for c in label if c.isalnum() or c in "-_") or "manual"
    target = folder / f"ttlx-{_stamp()}-{safe}.db"
    db.backup_to(target)
    for old in sorted(folder.glob("ttlx-*.db"))[:-BACKUP_KEEP]:
        try:
            old.unlink()
        except OSError:
            pass
    return target


def list_backups(db_or_path: "Database | Path | str | None" = None) -> list[dict[str, Any]]:
    folder = backups_dir(db_or_path)
    if not folder.is_dir():
        return []
    out = []
    for p in sorted(folder.glob("ttlx-*.db"), key=lambda x: x.stat().st_mtime, reverse=True):
        st = p.stat()
        out.append({"name": p.name, "path": str(p), "bytes": st.st_size,
                    "modified": datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds")})
    return out


def restore_backup(db: Database, backup: Path | str) -> dict[str, Any]:
    """Replace the live database with a backup after taking a safety snapshot."""
    src = Path(backup)
    if not src.is_file():
        raise FileNotFoundError(f"找不到备份文件: {src}")
    # Validate the backup first.
    probe = sqlite3.connect(str(src))
    try:
        row = probe.execute("PRAGMA quick_check").fetchone()
        if not row or str(row[0]).lower() != "ok":
            raise ValueError("备份文件损坏，无法恢复")
        tables = {r[0] for r in probe.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "questions" not in tables:
            raise ValueError("不是有效的 TTLX Studio 数据库备份")
    finally:
        probe.close()
    safety = create_backup(db, "pre-restore")
    db.close()
    tmp = db.path.with_name(db.path.name + ".restore.tmp")
    shutil.copy2(src, tmp)
    os.replace(tmp, db.path)
    for suffix in ("-wal", "-shm"):
        side = Path(str(db.path) + suffix)
        if side.exists():
            try:
                side.unlink()
            except OSError:
                pass
    fresh = Database(db.path)
    return {"ok": True, "restored_from": str(src), "safety_backup": str(safety),
            "questions": fresh.question_count()}


# --------------------------------------------------------------------------- helpers used by stores

def question_count(self: Database) -> int:
    with self.read() as conn:
        return int(conn.execute("SELECT COUNT(*) FROM questions").fetchone()[0])
Database.question_count = question_count  # type: ignore[attr-defined]
