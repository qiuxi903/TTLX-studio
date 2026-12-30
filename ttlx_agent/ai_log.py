"""Durable AI call log (SQLite ``ai_calls`` table).

Each AI request records its purpose, site/model, status, timing, token usage,
optional cost estimate, the model's reasoning text and final content.  Records
stay on the local machine and are trimmed to the newest ``MAX_ROWS`` entries.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from .storage import Database


MAX_ROWS = 1000
_LIST_COLUMNS = (
    "id, call_id, started_at, finished_at, site_id, site_name, model, purpose, status, error, "
    "latency_ms, first_token_ms, prompt_tokens, completion_tokens, reasoning_tokens, total_tokens, "
    "cost, usage_estimated, length(reasoning_text) AS reasoning_chars, "
    "length(content_text) AS content_chars, request_preview"
)


def _row(row: Any) -> dict[str, Any]:
    return {k: row[k] for k in row.keys()}


class AICallLogger:
    def __init__(self, db: Database | None):
        self.db = db

    def finish(self, record: dict[str, Any]) -> None:
        if self.db is None:
            return
        with self.db.tx() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO ai_calls("
                "call_id, started_at, finished_at, site_id, site_name, model, purpose, status, error, "
                "latency_ms, first_token_ms, prompt_tokens, completion_tokens, reasoning_tokens, total_tokens, "
                "cost, usage_estimated, reasoning_text, content_text, request_preview"
                ") VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    str(record.get("call_id") or ""),
                    str(record.get("started_at") or ""),
                    str(record.get("finished_at") or ""),
                    str(record.get("site_id") or ""),
                    str(record.get("site_name") or ""),
                    str(record.get("model") or ""),
                    str(record.get("purpose") or "chat"),
                    str(record.get("status") or "ok"),
                    str(record.get("error") or "")[:2000],
                    int(record.get("latency_ms") or 0),
                    int(record["first_token_ms"]) if record.get("first_token_ms") is not None else None,
                    int(record.get("prompt_tokens") or 0),
                    int(record.get("completion_tokens") or 0),
                    int(record.get("reasoning_tokens") or 0),
                    int(record.get("total_tokens") or 0),
                    float(record.get("cost") or 0.0),
                    1 if record.get("usage_estimated") else 0,
                    str(record.get("reasoning_text") or ""),
                    str(record.get("content_text") or ""),
                    str(record.get("request_preview") or "")[:500],
                ),
            )
            # Keep the table bounded so long-running use cannot grow without limit.
            conn.execute(
                "DELETE FROM ai_calls WHERE id NOT IN (SELECT id FROM ai_calls ORDER BY id DESC LIMIT ?)",
                (MAX_ROWS,),
            )

    def list(self, limit: int = 60, offset: int = 0, purpose: str = "") -> dict[str, Any]:
        if self.db is None:
            return {"items": [], "total": 0, "limit": limit, "offset": offset}
        limit = max(1, min(int(limit or 60), 200))
        offset = max(0, int(offset or 0))
        with self.db.read() as conn:
            if purpose and purpose != "all":
                total = conn.execute("SELECT COUNT(*) FROM ai_calls WHERE purpose=?", (purpose,)).fetchone()[0]
                rows = conn.execute(
                    f"SELECT {_LIST_COLUMNS} FROM ai_calls WHERE purpose=? ORDER BY id DESC LIMIT ? OFFSET ?",
                    (purpose, limit, offset),
                ).fetchall()
            else:
                total = conn.execute("SELECT COUNT(*) FROM ai_calls").fetchone()[0]
                rows = conn.execute(
                    f"SELECT {_LIST_COLUMNS} FROM ai_calls ORDER BY id DESC LIMIT ? OFFSET ?",
                    (limit, offset),
                ).fetchall()
        items = [_row(r) for r in rows]
        for item in items:
            item["usage_estimated"] = bool(item.get("usage_estimated"))
        return {"items": items, "total": int(total), "limit": limit, "offset": offset}

    def detail(self, call_id: str) -> dict[str, Any] | None:
        if self.db is None:
            return None
        with self.db.read() as conn:
            row = conn.execute("SELECT * FROM ai_calls WHERE call_id=?", (str(call_id),)).fetchone()
        if row is None:
            return None
        item = _row(row)
        item["usage_estimated"] = bool(item.get("usage_estimated"))
        return item

    def stats(self) -> dict[str, Any]:
        if self.db is None:
            return {
                "calls": 0, "ok": 0, "errors": 0, "prompt_tokens": 0, "completion_tokens": 0,
                "reasoning_tokens": 0, "total_tokens": 0, "cost": 0.0, "latency_ms": 0,
                "avg_latency_ms": 0, "today_calls": 0, "today_tokens": 0, "today_cost": 0.0,
                "models": 0,
            }
        today = datetime.now().strftime("%Y-%m-%d")
        with self.db.read() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS calls, "
                "COALESCE(SUM(CASE WHEN status='ok' THEN 1 ELSE 0 END),0) AS ok, "
                "COALESCE(SUM(CASE WHEN status!='ok' THEN 1 ELSE 0 END),0) AS errors, "
                "COALESCE(SUM(prompt_tokens),0) AS prompt_tokens, "
                "COALESCE(SUM(completion_tokens),0) AS completion_tokens, "
                "COALESCE(SUM(reasoning_tokens),0) AS reasoning_tokens, "
                "COALESCE(SUM(total_tokens),0) AS total_tokens, "
                "COALESCE(SUM(cost),0.0) AS cost, "
                "COALESCE(SUM(latency_ms),0) AS latency_ms, "
                "COALESCE(SUM(CASE WHEN started_at LIKE ? THEN 1 ELSE 0 END),0) AS today_calls, "
                "COALESCE(SUM(CASE WHEN started_at LIKE ? THEN total_tokens ELSE 0 END),0) AS today_tokens, "
                "COALESCE(SUM(CASE WHEN started_at LIKE ? THEN cost ELSE 0.0 END),0.0) AS today_cost, "
                "COUNT(DISTINCT model) AS models "
                "FROM ai_calls",
                (today + "%", today + "%", today + "%"),
            ).fetchone()
        out = _row(row)
        out["cost"] = round(float(out.get("cost") or 0.0), 6)
        out["today_cost"] = round(float(out.get("today_cost") or 0.0), 6)
        calls = int(out.get("calls") or 0)
        out["avg_latency_ms"] = int(int(out.get("latency_ms") or 0) / calls) if calls else 0
        return out

    def clear(self) -> int:
        if self.db is None:
            return 0
        with self.db.tx() as conn:
            n = conn.execute("SELECT COUNT(*) FROM ai_calls").fetchone()[0]
            conn.execute("DELETE FROM ai_calls")
        return int(n)
