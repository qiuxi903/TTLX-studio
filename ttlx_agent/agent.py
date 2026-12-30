"""The Python agent: orchestrates scan -> solve -> answer -> verify -> report."""

from __future__ import annotations

import json
import platform
import sys
import threading
import time
import traceback
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from . import __version__
from . import ai as ai_module
from .ai import AICache, AIError
from .ai_log import AICallLogger
from .automation import AutomationError, CancelledError, TTLXClient
from .bank import Bank, build_bank, empty_bank, save_bank
from .codec import TTLXCodecError, codec_encode, codec_open
from .config import Config
from .edge_guard import EdgeGuard, EdgeGuardError
from .normalize import norm, option_body, stem_key, valid_choice
from .paths import bank_file, data_dir, legacy_dir, runs_dir
from .questions import QuestionStore
from .storage import Database, create_backup, db_path, list_backups, migrate_legacy_json, restore_backup
from .report import build_report
from .saved_answers import SavedAnswerError, SavedAnswerReader, SavedRecord, find_model_dll, find_ps32, saved_as_dict
from .verifier import verify_approximate, verify_with_log
from . import wlks as wlks_module
from .wlks_guide import build_guide


# Long-form MySQL analysis needs far more room than a multiple-choice answer:
# the reasoning phase alone can consume several thousand tokens before the
# Markdown starts.  Keep the initial budget generous and let the generic
# retry logic double it up to MAX_REASONING_RETRY_TOKENS.
WLKS_ANALYSIS_MAX_TOKENS = 16384
WLKS_ANALYSIS_TIMEOUT_SECONDS = 240.0


class AgentError(RuntimeError):
    pass


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


class Agent:
    def __init__(
        self,
        *,
        config: Config | None = None,
        emit: Callable[[str, dict[str, Any]], None] | None = None,
        backend: Any = None,
        saved_reader: Any = None,
        ai_solver: Callable[..., dict[str, Any]] | None = None,
        ai_tester: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
    ):
        self.config = config or Config()
        self.emit = emit or (lambda _event, _payload: None)
        self._backend = backend
        self._backend_injected = backend is not None
        self.saved_reader = saved_reader
        self.ai_solver = ai_solver or ai_module.solve_question
        self.ai_tester = ai_tester or ai_module.test_connection
        # v1.5.0: one-time, verified migration of legacy JSON files into SQLite.
        # Old JSON files are copied to data/backup-json-pre-sqlite-<stamp>/ and
        # left untouched as read-only archives.
        self.storage: Database | None = None
        self.migration: dict[str, Any] = {}
        try:
            self.storage = Database()
            self.migration = migrate_legacy_json(self.storage)
            try:
                self.storage.auto_backup(min_interval_seconds=20 * 3600)
            except Exception:
                pass
        except Exception as exc:
            # Never block startup on a migration problem; the old JSON files
            # remain intact and a later start will retry the migration.
            self.migration = {"migrated": False, "error": str(exc)}
            self.storage = None
        self.ai_cache = AICache(db=self.storage) if self.storage is not None else AICache()
        self.ai_log = AICallLogger(self.storage)
        ai_module.configure_ai(sink=self._ai_event, logger=self.ai_log)
        self.cancel_event = threading.Event()
        self.edge_guard = EdgeGuard(
            lambda event, payload: self.emit(event, payload),
            process_name=str(self.config.client.get("process_name") or "TTStuentExam"),
        )
        self.bank_error = ""
        try:
            self.bank: Bank | None = Bank.load(build_if_missing=True)
        except Exception as exc:
            self.bank = None
            self.bank_error = str(exc)
        self.questions = QuestionStore(db=self.storage) if self.storage is not None else QuestionStore()
        self._wlks_ai_plan: dict[str, Any] | None = None
        if self.bank is not None:
            self.questions.sync_choice_from_bank(self.bank.data)
        self.ai_backfill: dict[str, Any] = {}
        try:
            self.ai_backfill = self._restore_ai_answers_to_questions()
        except Exception as exc:
            # A damaged legacy cache must never stop the desktop app from
            # starting; future solved answers are still recorded directly.
            self.ai_backfill = {"error": str(exc)}
        self.current_run_id: str | None = None
        self._meta: dict[str, Any] = {}

    # ------------------------------------------------------------------ helpers
    def _ai_event(self, event: str, payload: dict[str, Any]) -> None:
        self.emit(event, payload)

    def _run_ai_answer_index(self) -> dict[str, dict[str, Any]]:
        """Find question metadata in older run artifacts.

        Early AI-cache records stored only the normalized stem key and the
        answer.  The full stem/options still exist in the run's answers.json;
        use them once to backfill the visible question bank.
        """
        found: dict[str, dict[str, Any]] = {}
        try:
            dirs = sorted([d for d in runs_dir().iterdir() if d.is_dir()], key=lambda d: d.name)
        except OSError:
            return found
        for d in dirs:
            path = d / "answers.json"
            if not path.is_file():
                continue
            try:
                doc = _read_json(path)
            except Exception:
                continue
            for item in doc.get("items") or []:
                if not isinstance(item, dict) or not str(item.get("source") or "").startswith("ai"):
                    continue
                stem = str(item.get("stem") or "").strip()
                options = item.get("options")
                if not stem or not isinstance(options, list) or len(options) < 4:
                    continue
                key = stem_key(stem)
                if key:
                    found.setdefault(key, {**item, "options": [str(o) for o in options]})
        return found

    def _restore_ai_answers_to_questions(self) -> dict[str, Any]:
        """Reconcile durable AI answers with the flat question bank.

        New cache records carry their own question text.  Older records are
        enriched from run artifacts, then the cache is saved with the metadata
        so future startups can restore the question without scanning runs.
        """
        counts: dict[str, Any] = {"added": 0, "updated": 0, "enriched": 0, "unchanged": 0, "skipped": 0}
        cache_view = self.ai_cache.data
        if not isinstance(cache_view, dict) or not cache_view:
            return counts
        missing: list[tuple[str, dict[str, Any]]] = []
        for key, rec in list(cache_view.items()):
            if not isinstance(rec, dict):
                continue
            stem = str(rec.get("stem") or "").strip()
            options = rec.get("options")
            if not stem or not isinstance(options, list) or len(options) < 4:
                missing.append((key, rec))
                continue
            try:
                _, action = self.questions.record_ai_choice(stem, [str(o) for o in options], rec)
                counts[action] = int(counts.get(action, 0)) + 1
            except (TypeError, ValueError):
                counts["skipped"] += 1
        if not missing:
            return counts
        artifacts = self._run_ai_answer_index()
        cache_changed = False
        for key, rec in missing:
            item = artifacts.get(key)
            if not item:
                counts["skipped"] += 1
                continue
            stem = str(item.get("stem") or "").strip()
            options = [str(o) for o in item.get("options") or []]
            try:
                _, action = self.questions.record_ai_choice(stem, options, rec)
            except (TypeError, ValueError):
                counts["skipped"] += 1
                continue
            rec["stem"] = stem
            rec["options"] = options
            cache_changed = True
            counts[action] = int(counts.get(action, 0)) + 1
        if cache_changed:
            self.ai_cache.replace_all(self.ai_cache.data)
        return counts

    @property
    def backend(self) -> Any:
        if self._backend is None:
            self._backend = TTLXClient(self.config.client)
        return self._backend

    def reset_cancel(self) -> None:
        self.cancel_event.clear()

    def cancel(self) -> dict[str, Any]:
        self.cancel_event.set()
        self.emit("cancel_requested", {"run_id": self.current_run_id})
        return {"cancelled": True}

    def shutdown(self) -> None:
        """Stop background helpers and always resume a suspended practice client."""
        try:
            self.cancel_event.set()
        except Exception:
            pass
        try:
            self.edge_guard.stop()
        except Exception:
            try:
                self.edge_guard.emergency_resume()
            except Exception:
                pass
        try:
            ai_module.configure_ai(None, None)
        except Exception:
            pass

    def _ensure_guard_inactive(self) -> None:
        if self.edge_guard.active:
            raise AgentError("Edge 练习保护正在运行，练习客户端已暂停。请先在「工具箱」结束保护并恢复客户端，再执行答题操作。")

    def _require_bank(self) -> Bank:
        if self.bank is None:
            raise AgentError(f"题库不可用：{self.bank_error}")
        return self.bank

    def _new_run(self, total: int, mode: str) -> str:
        base = datetime.now().strftime("%Y%m%d-%H%M%S")
        run_id = base
        n = 2
        while (runs_dir() / run_id).exists():
            run_id = f"{base}-{n}"
            n += 1
        (runs_dir() / run_id).mkdir(parents=True, exist_ok=True)
        self.current_run_id = run_id
        self._meta = {"run_id": run_id, "created_at": _now(), "status": "created", "total": total, "mode": mode}
        _write_json(runs_dir() / run_id / "run.json", self._meta)
        return run_id

    def _run_dir(self, run_id: str | None = None) -> Path:
        rid = run_id or self.current_run_id
        if not rid:
            raise AgentError("还没有运行记录，请先执行扫描或一键智能答题")
        d = runs_dir() / rid
        if not d.is_dir():
            raise AgentError(f"找不到运行记录: {rid}")
        return d

    def _update_meta(self, run_id: str, **updates: Any) -> dict[str, Any]:
        path = runs_dir() / run_id / "run.json"
        meta: dict[str, Any] = {}
        if path.exists():
            try:
                meta = _read_json(path)
            except Exception:
                meta = {}
        meta.update(updates)
        meta["updated_at"] = _now()
        _write_json(path, meta)
        if run_id == self.current_run_id:
            self._meta = meta
        return meta

    def _load_scan(self, run_id: str | None = None) -> list[dict[str, Any]]:
        d = self._run_dir(run_id)
        path = d / "scan.json"
        if not path.exists():
            raise AgentError("还没有扫描结果，请先执行扫描")
        return _read_json(path)

    def _load_answers(self, run_id: str | None = None) -> dict[str, Any]:
        d = self._run_dir(run_id)
        path = d / "answers.json"
        if not path.exists():
            raise AgentError("还没有答案，请先执行 AI 解题")
        return _read_json(path)

    def _read_saved(self, paper_dir: str | Path) -> tuple[dict[str, SavedRecord], str]:
        try:
            if hasattr(self.backend, "read_saved"):
                records = self.backend.read_saved(paper_dir)
            else:
                if self.saved_reader is None:
                    self.saved_reader = SavedAnswerReader(self.config.client.get("install_dir"))
                records = self.saved_reader.read_dir(paper_dir)
            return dict(records), ""
        except SavedAnswerError as exc:
            return {}, str(exc)
        except Exception as exc:
            return {}, f"读取落盘答案失败: {exc}"

    def _prior_mapping(self, exclude_run_id: str | None = None) -> dict[str, str]:
        mapping: dict[str, str] = {}
        try:
            dirs = sorted([d for d in runs_dir().iterdir() if d.is_dir()], key=lambda d: d.stat().st_mtime, reverse=True)
        except OSError:
            return mapping
        for d in dirs:
            if d.name == exclude_run_id:
                continue
            p = d / "answer-run.json"
            if not p.exists():
                continue
            try:
                doc = _read_json(p)
            except Exception:
                continue
            for e in doc.get("entries") or []:
                if e.get("status") == "CLICKED" and e.get("file") and e.get("stem"):
                    mapping.setdefault(stem_key(e["stem"]), str(e["file"]))
        return mapping

    def _client_status(self) -> dict[str, Any]:
        """Per-client process state for the header chips (TTLX and WLKS separately)."""
        try:
            clients = wlks_module.find_mysql_clients(self.config)
        except Exception:
            clients = []
        ttlx = next((c for c in clients if c.get("kind") == "ttlx"), None)
        wlks = next((c for c in clients if c.get("kind") == "wlks"), None)
        return {
            "ttlx_running": bool(ttlx),
            "ttlx_pid": int(ttlx.get("pid") or 0) if ttlx else 0,
            "ttlx_name": str(ttlx.get("name") or "") if ttlx else "",
            "wlks_running": bool(wlks),
            "wlks_pid": int(wlks.get("pid") or 0) if wlks else 0,
            "wlks_name": str(wlks.get("name") or "") if wlks else "",
        }

    # ------------------------------------------------------------------ status / config
    def status(self) -> dict[str, Any]:
        client_status = self.backend.status()
        bank = self.bank
        reader_ok, reader_msg = False, ""
        try:
            reader = self.saved_reader or SavedAnswerReader(self.config.client.get("install_dir"))
            reader_ok, reader_msg = reader.available()
        except Exception as exc:
            reader_msg = str(exc)
        ai = self.config.ai
        return {
            "version": __version__,
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "client": client_status,
            "bank": bank.summary() if bank else {"stats": {}, "papers": [], "error": self.bank_error},
            "ai": {
                "ready": self.config.ai_ready(),
                "provider": ai.get("provider"),
                "base_url": ai.get("base_url"),
                "model": ai.get("model"),
                "api_key_set": bool(ai.get("api_key")),
                "api_key_hint": self.config.public()["ai"].get("api_key_hint", ""),
                "site_id": ai.get("active_site"),
                "site_name": str((self.config.ai_site() or {}).get("name") or ""),
                "sites": len(self.config.ai.get("sites") or []),
                "usage": self.ai_log.stats(),
            },
            "saved_reader": {"available": reader_ok, "message": reader_msg},
            "legacy_dir": str(legacy_dir()),
            "legacy_exists": (legacy_dir() / "answers").is_dir(),
            "current_run_id": self.current_run_id,
            "edge_guard": self.edge_guard.status(),
            "clients": self._client_status(),
            "questions": self.questions.stats(),
            "storage": self.storage_info(),
            "config": self.config.public(),
        }

    # ------------------------------------------------------------------ toolbox: Edge guard / codec
    def edge_guard_start(self) -> dict[str, Any]:
        try:
            return self.edge_guard.start()
        except EdgeGuardError as exc:
            raise AgentError(str(exc)) from exc

    def edge_guard_stop(self) -> dict[str, Any]:
        return self.edge_guard.stop()

    def edge_guard_status(self) -> dict[str, Any]:
        return self.edge_guard.status()

    def codec_open(self, path: str) -> dict[str, Any]:
        try:
            return codec_open(path)
        except TTLXCodecError as exc:
            raise AgentError(str(exc)) from exc

    def codec_encode(self, target: str, text: str, edit_path: str | None = None) -> dict[str, Any]:
        try:
            return codec_encode(target, text, edit_path)
        except TTLXCodecError as exc:
            raise AgentError(str(exc)) from exc

    def get_config(self) -> dict[str, Any]:
        return self.config.public()

    def save_config(self, patch: dict[str, Any]) -> dict[str, Any]:
        public = self.config.update(patch or {})
        if not self._backend_injected:
            self._backend = None
        self.emit("config_updated", public)
        return public

    def test_ai(self, settings: dict[str, Any] | None = None) -> dict[str, Any]:
        """Test one site/key/model.  Unsaved overrides (base_url, model, a new
        api_key) are accepted so the UI can test before saving."""
        overrides = dict(settings or {})
        site_id = str(overrides.pop("site_id", "") or "") or None
        key_id = str(overrides.pop("key_id", "") or "") or None
        cfg = self.config.ai_settings_for(site_id, key_id)
        for k, v in overrides.items():
            if k == "api_key" and (not v or str(v) in {"已保存", "********"}):
                continue
            if k in {"api_key_set", "api_key_hint", "site_name"}:
                continue
            cfg[k] = v
        try:
            if self.ai_tester is ai_module.test_connection:
                with ai_module.call_context(purpose="test", preview="连接测试"):
                    result = self.ai_tester(cfg)
            else:
                result = self.ai_tester(cfg)
        except AIError as exc:
            return {"ok": False, "error": str(exc), "status": exc.status}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        if isinstance(result, dict):
            result = dict(result)
            result.setdefault("site_id", cfg.get("site_id") or "")
            result.setdefault("site_name", cfg.get("site_name") or "")
        return result

    # ------------------------------------------------------------------ AI management / monitoring
    def ai_config(self) -> dict[str, Any]:
        return self.config.ai_public()

    def _ai_config_changed(self) -> dict[str, Any]:
        public = self.config.public()
        self.emit("config_updated", public)
        return public["ai"]

    def ai_site_save(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.config.ai_site_save(payload or {})
        return self._ai_config_changed()

    def ai_site_delete(self, site_id: str) -> dict[str, Any]:
        self.config.ai_site_delete(str(site_id or ""))
        return self._ai_config_changed()

    def ai_site_activate(self, site_id: str) -> dict[str, Any]:
        self.config.ai_site_activate(str(site_id or ""))
        return self._ai_config_changed()

    def ai_key_add(self, site_id: str, name: str, key: str) -> dict[str, Any]:
        self.config.ai_key_add(str(site_id or ""), str(name or ""), str(key or ""))
        return self._ai_config_changed()

    def ai_key_delete(self, site_id: str, key_id: str) -> dict[str, Any]:
        self.config.ai_key_delete(str(site_id or ""), str(key_id or ""))
        return self._ai_config_changed()

    def ai_key_activate(self, site_id: str, key_id: str) -> dict[str, Any]:
        self.config.ai_key_activate(str(site_id or ""), str(key_id or ""))
        return self._ai_config_changed()

    def ai_key_rename(self, site_id: str, key_id: str, name: str) -> dict[str, Any]:
        self.config.ai_key_rename(str(site_id or ""), str(key_id or ""), str(name or ""))
        return self._ai_config_changed()

    def ai_model_add(self, site_id: str, model_id: str, name: str = "", price_in: Any = 0, price_out: Any = 0) -> dict[str, Any]:
        self.config.ai_model_add(str(site_id or ""), str(model_id or ""), str(name or ""), price_in, price_out)
        return self._ai_config_changed()

    def ai_model_delete(self, site_id: str, model_id: str) -> dict[str, Any]:
        self.config.ai_model_delete(str(site_id or ""), str(model_id or ""))
        return self._ai_config_changed()

    def ai_model_activate(self, site_id: str, model_id: str) -> dict[str, Any]:
        self.config.ai_model_activate(str(site_id or ""), str(model_id or ""))
        return self._ai_config_changed()

    def ai_models_fetch(self, site_id: str | None = None, key_id: str | None = None) -> dict[str, Any]:
        site = self.config.ai_site(site_id)
        if not site:
            raise AgentError("找不到 AI 站点")
        cfg = self.config.ai_settings_for(site.get("id"), key_id)
        if not str(cfg.get("base_url") or "").strip():
            raise AgentError("请先填写该站点的接口地址（Base URL）")
        result = ai_module.list_models(cfg)
        ids = [str(m) for m in result.get("models") or []]
        merged = self.config.ai_models_merge(str(site.get("id") or ""), ids)
        self._ai_config_changed()
        return {
            "ok": True,
            "site_id": site.get("id"),
            "models": ids,
            "count": len(ids),
            "added": merged.get("added", 0),
            "total": merged.get("total", 0),
            "endpoint": result.get("endpoint"),
            "latency_ms": result.get("latency_ms", 0),
            "config": self.config.ai_public(),
        }

    def ai_calls(self, limit: int = 60, offset: int = 0, purpose: str = "") -> dict[str, Any]:
        data = self.ai_log.list(limit=limit, offset=offset, purpose=purpose)
        data["stats"] = self.ai_log.stats()
        return data

    def ai_stats(self) -> dict[str, Any]:
        return self.ai_log.stats()

    def ai_call_detail(self, call_id: str) -> dict[str, Any]:
        item = self.ai_log.detail(str(call_id or ""))
        if item is None:
            raise AgentError(f"找不到 AI 调用记录: {call_id}")
        return item

    def ai_calls_clear(self) -> dict[str, Any]:
        removed = self.ai_log.clear()
        return {"removed": removed, "stats": self.ai_log.stats()}

    def get_bank(self) -> dict[str, Any]:
        bank = self._require_bank()
        return {"stats": bank.stats, "built_at": bank.data.get("built_at"), "papers": bank.papers, "conflicts": len(bank.data.get("conflicts") or [])}

    def rebuild_bank(self) -> dict[str, Any]:
        try:
            data = build_bank(legacy_dir())
        except FileNotFoundError:
            # Keep the rebuild action usable on a clean install: with no
            # optional legacy helper folder, the historical bank is simply empty.
            data = empty_bank()
        save_bank(data, bank_file())
        self.bank = Bank(data, bank_file())
        self.questions.sync_choice_from_bank(data)
        self.bank_error = ""
        summary = self.bank.summary()
        summary["legacy_exists"] = (legacy_dir() / "answers").is_dir()
        self.emit("bank_updated", summary)
        return summary

    # ------------------------------------------------------------------ flat question bank / WLKS MySQL
    def get_questions(
        self,
        query: str = "",
        kind: str = "all",
        page: int = 1,
        page_size: int = 50,
    ) -> dict[str, Any]:
        """Paged/filtered question bank query executed in SQLite."""
        res = self.questions.search(query, kind=kind or "all", page=page, page_size=page_size)
        res["stats"] = self.questions.stats()
        res["filtered"] = res["total"]
        return res

    def update_question(self, question_id: str, patch: dict[str, Any]) -> dict[str, Any]:
        record = self.questions.update_question(str(question_id or ""), patch or {})
        self.emit("questions_updated", self.questions.stats())
        return {"ok": True, "question": record, "stats": self.questions.stats()}

    def delete_questions(self, ids: list[str] | None = None, *, all_matching: dict[str, Any] | None = None) -> dict[str, Any]:
        """Delete selected question ids, or every row matching a filter.

        ``all_matching={"query": "...", "kind": "..."}`` deletes all matching
        rows (used by "select all" + bulk delete) in one transaction.
        """
        if all_matching is not None:
            res = self.questions.search(
                str(all_matching.get("query") or ""), kind=str(all_matching.get("kind") or "all"),
                page=1, page_size=500, ids_only=True,
            )
            # Loop pages until no matching ids remain (search is stable while deleting).
            removed = 0
            while True:
                ids_now = self.questions.search(
                    str(all_matching.get("query") or ""), kind=str(all_matching.get("kind") or "all"),
                    page=1, page_size=500, ids_only=True,
                )["items"]
                if not ids_now:
                    break
                removed += self.questions.delete_many(ids_now)
                if removed > 1_000_000:
                    break
        else:
            removed = self.questions.delete_many(ids or [])
        self.emit("questions_updated", self.questions.stats())
        return {"ok": True, "deleted": removed, "stats": self.questions.stats()}

    def export_questions(self, *, kind: str = "all", output: str | None = None, ids: list[str] | None = None) -> dict[str, Any]:
        """Export questions as the legacy JSON document (for backup / sharing)."""
        items = self.questions.export_items(kind=kind or "all", ids=ids)
        doc = {"version": 1, "exported_at": _now(), "items": items}
        if output:
            target = Path(output).expanduser().resolve()
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
            return {"ok": True, "path": str(target), "count": len(items)}
        return {"ok": True, "count": len(items), "document": doc}

    def import_questions(self, document: Any, *, replace: bool = False) -> dict[str, Any]:
        if isinstance(document, str):
            text = document
            try:
                document = json.loads(Path(text).read_text(encoding="utf-8-sig")) if Path(text).is_file() else json.loads(text)
            except Exception as exc:
                raise AgentError(f"无法读取要导入的题库：{exc}") from exc
        items = document.get("items") if isinstance(document, dict) else document
        if not isinstance(items, list):
            raise AgentError("导入内容格式不正确：需要包含 items 列表的 JSON")
        res = self.questions.import_items(items, replace=replace)
        self.emit("questions_updated", self.questions.stats())
        return {"ok": True, **res, "stats": self.questions.stats()}

    def storage_info(self) -> dict[str, Any]:
        db = self.storage or self.questions.db
        info: dict[str, Any] = {
            "engine": "sqlite",
            "path": str(db.path),
            "exists": Path(db.path).is_file(),
            "schema_version": db.get_meta("schema_version"),
            "migrated_at": db.get_meta("legacy_json_migrated"),
            "migration": self.migration,
            "backups": len(list_backups(db)),
        }
        try:
            info["bytes"] = Path(db.path).stat().st_size
        except OSError:
            info["bytes"] = 0
        return info

    def backup_storage(self, label: str = "manual") -> dict[str, Any]:
        db = self.storage or self.questions.db
        path = create_backup(db, label)
        return {"ok": True, "path": str(path), "backups": list_backups(db)}

    def restore_storage(self, backup: str) -> dict[str, Any]:
        db = self.storage or self.questions.db
        res = restore_backup(db, backup)
        # Re-open stores on the restored database.
        self.storage = Database(db.path)
        self.questions = QuestionStore(db=self.storage)
        self.ai_cache = AICache(db=self.storage)
        try:
            self.bank = Bank.load(build_if_missing=True)
        except Exception as exc:
            self.bank_error = str(exc)
        self.emit("questions_updated", self.questions.stats())
        return res

    def list_backups(self) -> list[dict[str, Any]]:
        return list_backups(self.storage or self.questions.db)

    def _practical_record(self, question_id: str | None = None) -> dict[str, Any] | None:
        if question_id:
            record = self.questions.get(question_id)
            if record is not None:
                return record if record.get("kind") == "mysql_practical" else None
            # The UI may still hold an old hash id after a repeated collect
            # merged the same question under its original id.  Guide / AI
            # actions for that id should use the most recently stored
            # practical question rather than claiming nothing was collected.
        practical = [it for it in self.questions.items if it.get("kind") == "mysql_practical"]
        if not practical:
            return None
        # For status / SQL actions without an id, use the practical question
        # collected most recently.  List position alone was stale: updating a
        # merged db_ticket record kept its old index below an older WLKS
        # chinese_music_library entry, so status probed a DB that belonged to
        # a different exam and reported "database does not exist".
        return max(practical, key=lambda it: str(it.get("collected_at") or ""))

    def wlks_status(self) -> dict[str, Any]:
        clients = wlks_module.find_mysql_clients(self.config)
        record = self._practical_record()
        mysql = wlks_module.mysql_status(self.config, record)
        return {
            "wlks_running": any(c.get("kind") == "wlks" for c in clients),
            "ttlx_running": any(c.get("kind") == "ttlx" for c in clients),
            "mysql_clients": clients,
            "pid": clients[0]["pid"] if clients else 0,
            "mysql": mysql,
            "question_count": self.questions.stats().get("mysql_practical", 0),
            "last_question_id": record.get("id") if record else None,
            "last_question_title": record.get("title") if record else None,
            "last_question_has_guide": bool(record and build_guide(record)),
        }

    def wlks_read_question(self) -> dict[str, Any]:
        try:
            record = wlks_module.read_and_collect(self.questions, self.config)
        except wlks_module.WlksError as exc:
            raise AgentError(str(exc)) from exc
        cached = record.get("mysql_answer") if isinstance(record.get("mysql_answer"), dict) else {}
        cached_steps = cached.get("steps") if cached.get("plan_ready") else None
        self._wlks_ai_plan = (
            {"question_id": record.get("id"), "steps": cached_steps}
            if isinstance(cached_steps, list) and cached_steps else None
        )
        self.emit("questions_updated", self.questions.stats())
        self.emit("wlks_question", {"id": record["id"], "title": record["title"], "tasks": len(record.get("tasks") or []), "answer_folder": record.get("answer_folder") or "", "guide_available": record.get("guide_available", False)})
        return record

    def wlks_guide(self, question_id: str | None = None) -> dict[str, Any]:
        record = self._practical_record(question_id)
        if not record:
            raise AgentError("还没有收集到 MySQL 实操题，请先点击「读取当前题目」")
        cached = record.get("mysql_answer") if isinstance(record.get("mysql_answer"), dict) else {}
        if cached.get("plan_ready") and cached.get("steps"):
            return {
                "available": False,
                "question_id": record.get("id"),
                "message": "这道 MySQL 题已保存可执行解答，可直接应用题库答案，无需联网或重新调用 AI。",
            }
        return {
            "available": False,
            "question_id": record.get("id"),
            "message": "当前题目还没有保存解答。联网时点击「仅解题」或「一键智能答题」生成；生成成功后会自动保存到题库，下次相同题目可离线套用。",
        }

    def wlks_apply_all(self, question_id: str | None = None, confirm: bool = False) -> dict[str, Any]:
        try:
            result = wlks_module.apply_guide(self.questions, self.config, question_id, confirm=confirm)
        except wlks_module.WlksError as exc:
            raise AgentError(str(exc)) from exc
        self.emit("wlks_apply_result", result)
        return result

    def wlks_run_sql(self, sql: str, question_id: str | None = None) -> dict[str, Any]:
        record = self._practical_record(question_id)
        try:
            return wlks_module.run_sql(self.config, sql, record)
        except wlks_module.WlksError as exc:
            raise AgentError(str(exc)) from exc

    def wlks_ai_analyze(self, question_id: str | None = None) -> dict[str, Any]:
        record = self._practical_record(question_id)
        if not record:
            raise AgentError("还没有收集到 MySQL 实操题，请先点击「读取当前题目」")
        if not self.config.ai_ready():
            raise AgentError("AI 未配置：请先在「设置」填写 API Key 与模型")
        try:
            schema = wlks_module.get_schema_text(self.config, record)
        except Exception as exc:
            schema = f"（读取数据库结构失败：{exc}）"
        system = (
            "你是一位耐心、严谨的 MySQL 实训老师，擅长把实操题拆成可执行步骤并讲清原理。"
            "你只输出一个合法 JSON 对象，不输出 Markdown 代码围栏，不输出 JSON 以外的任何文字。"
        )
        templates = wlks_module.answer_file_templates(record)
        template_block = ""
        if templates:
            sections = "\n\n".join(f"### {item['name']}\n{item['content']}" for item in templates)
            template_block = "\n\n【试题文件夹现有答案文件（原文）】\n" + sections
        user = (
            "下面是一道 MySQL 实操练习题，以及当前练习数据库的结构。请给出完整的逐步参考解答，"
            "并同时给出可以被程序一键执行的最终操作清单。\n\n"
            "请严格输出如下 JSON（字段名必须一致）：\n"
            '{"markdown":"给学生看的完整 Markdown 分步解析","steps":[{"no":1,"title":"...","sql":["..."],"file":null,"content":null}]}\n\n'
            "要求：\n"
            "1. markdown 是给学生看的简洁、排版清晰的 Markdown 解析。每题用 `## 第 N 题 · 简短标题` 分节，"
            "下面用短段落或列表讲关键点，SQL 单独放进 ```sql 代码块；每题只保留必要的最终答案和关键说明，"
            "不要整段复述题干、不要寒暄、不要写多余推理或备选方案。必须覆盖每个题号，但控制篇幅、优先快速给结果。\n"
            "2. steps 必须覆盖题目的每一个编号，按题号顺序给出真正要执行的最终结果，不能只写 txt 而遗漏数据库操作。\n"
            "3. sql 是必须实际在当前练习数据库执行的最终 SQL 字符串数组。凡是创建/修改表、视图、触发器、存储过程，"
            "或新增/修改/删除数据的题目，都必须把对应 SQL 放进 sql；执行后要真实保存在 MySQL 数据库里。\n"
            "4. 补全“触发器.txt / 存储过程.txt”等模板时，既要给 file 和完整 content，也必须同时给 sql："
            "sql 里必须包含与补全后文件一致的完整 CREATE TRIGGER / CREATE PROCEDURE 语句，并在数据库中创建该对象；"
            "只填本地 txt 不算完成。只要求保存查询语句的 .sql 文件（纯 SELECT）可以 file+content、sql 留空。\n"
            "5. file 只填单个文件名，content 填完整文件内容，不要包含文件夹路径。若给了现有答案文件模板，"
            "必须保留标记以外全部原始代码、注释、空行和缩进，只把【】空位替换成缺少的关键字/变量，并删除【】标记；"
            "禁止重写或增删模板其它代码。最终答案里不能残留【】占位符。\n"
            "6. sql 语句不要放连接命令、USE、SHOW、DESC、SELECT 验证查询或解释。SQL 必须可单独执行，"
            "TRIGGER/存储过程写成一个完整 CREATE 语句，不要使用 DELIMITER。同一题既改数据库又写文件时 fields 都要给；"
            "不需要的字段为 null 或 []。\n"
            "7. 建表/改表必须逐列写全题面的名称、类型、长度、可空性、默认值、主键/自增/外键等。注意 TTLX 此考试平台的判分习惯："
            "题面只写“TIMESTAMP，不能为空”的插入/记录时间列，标准答案还可能检查 `DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP`；"
            "为了拿到平台满分，这类没有被题面另行规定默认/更新行为的 TIMESTAMP 列请显式同时写出这两个属性，"
            "并在 markdown 里注明“这是按平台标准答案的 ON UPDATE 判分习惯，实际插入时间的语义只需 DEFAULT CURRENT_TIMESTAMP”。"
            "若题面明确给了别的默认值或更新时间行为，则以题面为准。\n"
            "8. TTLX/WLKS 自动判分会逐字检查 SQL 关键词：统计行数、次数、数量等计数题必须写 `COUNT(*)`，"
            "不要用 COUNT(字段) 或 COUNT(1) 代替（即使语义上也能算对）；必须保留题面或模板已有的函数关键字、"
            "表名、列名和列别名。写成文件的查询必须是完整、可直接执行的一条 SELECT，并保留模板原文的其余部分。\n"
            "9. 只输出合法 JSON，字符串内换行用 \\n 转义，不要输出多余文字。\n\n"
            f"【题目】\n{record.get('stem') or ''}\n\n【当前数据库结构】\n{schema}"
            f"{template_block}\n"
        )
        analysis_settings = dict(self.config.ai_settings_for())
        try:
            analysis_timeout = float(analysis_settings.get("timeout") or 60)
        except (TypeError, ValueError):
            analysis_timeout = 60.0
        # The default 60s is too short for a reasoning model writing a
        # multi-thousand-token MySQL guide; only this long-form call is extended.
        analysis_settings["timeout"] = max(analysis_timeout, WLKS_ANALYSIS_TIMEOUT_SECONDS)
        try:
            with ai_module.call_context(purpose="mysql", preview=str(record.get("stem") or "")[:200]):
                content, meta = ai_module.chat_completion(
                    [{"role": "system", "content": system}, {"role": "user", "content": user}],
                    analysis_settings, max_tokens=WLKS_ANALYSIS_MAX_TOKENS,
                )
        except AIError as exc:
            raise AgentError(str(exc)) from exc
        truncated = bool(meta.get("truncated"))
        try:
            if truncated:
                raise wlks_module.WlksError("AI 输出达到上限，可执行方案不完整")
            parsed = wlks_module.normalize_ai_plan(content)
            expected = [int(t["no"]) for t in (record.get("tasks") or []) if "no" in t]
            have = {int(s.get("no") or 0) for s in parsed.get("steps") or []}
            missing = [no for no in expected if no not in have]
            if missing:
                raise wlks_module.WlksError(
                    "AI 方案缺少第 " + "、".join(str(n) for n in missing) + " 题的可执行步骤，拒绝一键写入"
                )
        except wlks_module.WlksError as exc:
            parsed = None
            plan_error = str(exc)
        else:
            plan_error = ""
        answer_saved = False
        saved_at = ""
        save_error = ""
        if parsed:
            markdown = parsed.get("markdown") or "（AI 未返回文字解析，仅返回了可执行步骤）"
            steps = parsed["steps"]
            self._wlks_ai_plan = {"question_id": record.get("id"), "steps": steps}
            try:
                saved_info = wlks_module.save_ai_answer(
                    self.questions, record.get("id"), markdown=markdown, steps=steps,
                    model=str(meta.get("model") or ""), latency_ms=meta.get("latency_ms"),
                    max_tokens=meta.get("max_tokens"), truncated=truncated, plan_error=plan_error,
                )
                answer_saved = True
                saved_at = saved_info["answer"].get("generated_at") or ""
            except Exception as exc:
                # Displaying the freshly generated answer is still useful even
                # if persisting to the local bank fails (for example read-only
                # disk); surface the save error separately.
                save_error = str(exc)
        else:
            steps = []
            markdown = content.rstrip()
            if truncated:
                markdown += "\n\n> 注意：AI 输出达到本次额度上限，以上解析可能不完整。可改用非推理模型，或稍后重试。"
            elif plan_error:
                markdown += "\n\n> 未能从 AI 返回内容中提取可执行步骤：" + plan_error
        return {
            "ok": True,
            "markdown": markdown,
            "model": meta.get("model"),
            "latency_ms": meta.get("latency_ms"),
            "truncated": truncated,
            "max_tokens": meta.get("max_tokens"),
            "apply_ready": bool(parsed),
            "plan_steps": len(steps),
            "plan_error": plan_error,
            "answer_saved": answer_saved,
            "saved_at": saved_at,
            "save_error": save_error,
            "steps": steps,
            "plan_summary": [
                {"no": s["no"], "title": s["title"], "sql_count": len(s.get("sql") or []), "file": s.get("file")}
                for s in steps
            ],
        }

    def wlks_ai_apply(self, question_id: str | None = None, confirm: bool = False) -> dict[str, Any]:
        record = self._practical_record(question_id)
        if not record:
            raise AgentError("还没有收集到 MySQL 实操题，请先点击「读取当前题目」")
        plan = self._wlks_ai_plan
        from_bank = False
        if not plan or plan.get("question_id") != record.get("id"):
            cached = record.get("mysql_answer") if isinstance(record.get("mysql_answer"), dict) else {}
            cached_steps = cached.get("steps") if cached.get("plan_ready") else None
            if isinstance(cached_steps, list) and cached_steps:
                plan = {"question_id": record.get("id"), "steps": cached_steps}
                self._wlks_ai_plan = plan
                from_bank = True
            else:
                raise AgentError("还没有可写入的 MySQL 方案：请先联网做一次「AI 解析」；成功后会保存到题库供以后离线套用")
        try:
            result = wlks_module.apply_ai_plan(
                self.questions, self.config, record.get("id"), plan.get("steps") or [], confirm=confirm,
            )
        except wlks_module.WlksError as exc:
            raise AgentError(str(exc)) from exc
        if isinstance(result, dict):
            result["from_bank"] = from_bank
        self.emit("wlks_ai_apply_result", result)
        return result

    def _current_mysql_plan(self, record: dict[str, Any]) -> tuple[list[dict[str, Any]], str]:
        """Return the executable steps for the current practical question."""
        plan = self._wlks_ai_plan
        if plan and plan.get("question_id") == record.get("id") and plan.get("steps"):
            return plan["steps"], "session"
        cached = record.get("mysql_answer") if isinstance(record.get("mysql_answer"), dict) else {}
        cached_steps = cached.get("steps") if cached.get("plan_ready") else None
        if isinstance(cached_steps, list) and cached_steps:
            self._wlks_ai_plan = {"question_id": record.get("id"), "steps": cached_steps}
            return cached_steps, "bank"
        return [], ""

    def wlks_solve(self, question_id: str | None = None, mode: str | None = None) -> dict[str, Any]:
        """Solve the current MySQL question honouring the selected mode.

        bank_only / bank_first reuse the answer saved in the local question
        bank without any network call; ai_only or a bank miss calls AI and
        saves the resulting executable plan back to the bank.
        """
        mode = str(mode or self.config.agent.get("mode") or "bank_first")
        record = self._practical_record(question_id)
        if not record:
            raise AgentError("还没有收集到 MySQL 实操题，请先点击「读取当前题目」")
        cached = record.get("mysql_answer") if isinstance(record.get("mysql_answer"), dict) else {}
        cached_steps = cached.get("steps") if cached.get("plan_ready") and not cached.get("truncated") else None
        has_cached = isinstance(cached_steps, list) and bool(cached_steps)
        if mode in {"bank_only", "bank_first"} and has_cached:
            self._wlks_ai_plan = {"question_id": record.get("id"), "steps": cached_steps}
            steps = cached_steps
            return {
                "ok": True,
                "markdown": str(cached.get("markdown") or ""),
                "model": str(cached.get("model") or ""),
                "latency_ms": cached.get("latency_ms"),
                "truncated": False,
                "max_tokens": cached.get("max_tokens"),
                "apply_ready": True,
                "plan_steps": len(steps),
                "plan_error": "",
                "answer_saved": True,
                "saved_at": cached.get("generated_at") or "",
                "save_error": "",
                "from_bank": True,
                "mode": mode,
                "steps": steps,
                "plan_summary": [
                    {"no": s.get("no"), "title": s.get("title"), "sql_count": len(s.get("sql") or []), "file": s.get("file")}
                    for s in steps if isinstance(s, dict)
                ],
            }
        if mode == "bank_only":
            return {
                "ok": True,
                "markdown": "> 本地题库中还没有保存这道 MySQL 题的解答。当前为「仅本地题库」模式，未调用 AI；切换到「题库优先 + AI 补漏」或「仅 AI 解题」后点击「仅解题」即可联网生成，生成后会自动保存供下次离线套用。",
                "model": "",
                "latency_ms": None,
                "truncated": False,
                "max_tokens": None,
                "apply_ready": False,
                "plan_steps": 0,
                "plan_error": "本地题库未命中",
                "answer_saved": False,
                "saved_at": "",
                "save_error": "",
                "from_bank": False,
                "mode": mode,
                "steps": [],
                "plan_summary": [],
            }
        result = self.wlks_ai_analyze(question_id)
        result["from_bank"] = False
        result["mode"] = mode
        return result

    def wlks_verify(self, question_id: str | None = None, apply_result: dict[str, Any] | None = None) -> dict[str, Any]:
        record = self._practical_record(question_id)
        if not record:
            raise AgentError("还没有收集到 MySQL 实操题，请先点击「读取当前题目」")
        steps, _source = self._current_mysql_plan(record)
        if not steps:
            raise AgentError("还没有可校验的方案，请先点击「仅解题」生成解答（或读取已保存答案）")
        try:
            return wlks_module.verify_ai_plan(record, self.config, steps, apply_result=apply_result)
        except wlks_module.WlksError as exc:
            raise AgentError(str(exc)) from exc

    def wlks_report(self, question_id: str | None = None, apply_result: dict[str, Any] | None = None, verification: dict[str, Any] | None = None) -> dict[str, Any]:
        record = self._practical_record(question_id)
        if not record:
            raise AgentError("还没有收集到 MySQL 实操题，请先点击「读取当前题目」")
        steps, source = self._current_mysql_plan(record)
        cached = record.get("mysql_answer") if isinstance(record.get("mysql_answer"), dict) else {}
        markdown = str(cached.get("markdown") or "") if cached.get("plan_ready") else ""
        model = str(cached.get("model") or "")
        if not steps and not markdown:
            raise AgentError("还没有可生成报告的内容，请先完成「仅解题」")
        if verification is None and steps:
            try:
                verification = wlks_module.verify_ai_plan(record, self.config, steps, apply_result=apply_result)
            except Exception:
                verification = None
        text = wlks_module.build_mysql_report(
            record, markdown, steps, model=model,
            mode="题库保存解答" if source == "bank" else "AI 解析",
            apply_result=apply_result, verification=verification,
        )
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        safe_id = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in str(record.get("id") or "mysql"))[:40]
        path = runs_dir() / f"mysql-report-{safe_id}-{stamp}.md"
        path.write_text(text, encoding="utf-8")
        return {"ok": True, "path": str(path), "markdown": text, "question_id": record.get("id")}

    def list_runs(self, limit: int = 20) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        try:
            dirs = sorted([d for d in runs_dir().iterdir() if d.is_dir()], key=lambda d: d.stat().st_mtime, reverse=True)
        except OSError:
            return out
        for d in dirs[:limit]:
            p = d / "run.json"
            if not p.exists():
                continue
            try:
                meta = _read_json(p)
            except Exception:
                continue
            meta["has_report"] = (d / "report.md").exists()
            out.append(meta)
        return out

    # ------------------------------------------------------------------ scan
    def scan(self, total: int | None = None, run_id: str | None = None) -> dict[str, Any]:
        self._ensure_guard_inactive()
        total = int(total if total is not None else self.config.client.get("default_total", 70))
        mode = str(self.config.agent.get("mode") or "bank_first")
        if run_id:
            self.current_run_id = run_id
            self._run_dir(run_id)
            self._update_meta(run_id, status="scanning", total=total)
            rid = run_id
        else:
            rid = self._new_run(total, mode)
        self._update_meta(rid, status="scanning", total=total)
        self.emit("stage", {"stage": "scan", "status": "started", "run_id": rid, "total": total})

        def on_progress(p: dict[str, Any]) -> None:
            self.emit("scan_progress", {"run_id": rid, **p})

        try:
            scan = self.backend.scan(total, progress_cb=on_progress, cancel_event=self.cancel_event)
        except CancelledError:
            self._update_meta(rid, status="cancelled")
            raise
        except AutomationError as exc:
            # A read-only review page is a deliberate stop, not a scan result.
            # Record the reason and leave the run visible in history.
            self._update_meta(rid, status="error", message=str(exc))
            self.emit("stage", {"stage": "scan", "status": "blocked", "run_id": rid, "message": str(exc)})
            raise
        _write_json(runs_dir() / rid / "scan.json", scan)
        valid = [it for it in scan if valid_choice(it)]
        invalid = [int(it.get("q", 0)) for it in scan if not valid_choice(it)]
        summary = {
            "run_id": rid, "total": total, "valid": len(valid), "invalid_numbers": invalid,
            "unsettled": [int(it["q"]) for it in valid if not it.get("settled", True)],
        }
        self._update_meta(rid, status="scanned", scanned_valid=len(valid), scanned_total=total)
        self.emit("stage", {"stage": "scan", "status": "finished", **summary})
        return summary

    # ------------------------------------------------------------------ solve
    def solve(self, run_id: str | None = None, mode: str | None = None, *, use_cache: bool = True) -> dict[str, Any]:
        rid = run_id or self.current_run_id
        d = self._run_dir(rid)
        scan = self._load_scan(rid)
        mode = mode or str(self.config.agent.get("mode") or "bank_first")
        valid_items = sorted([it for it in scan if valid_choice(it)], key=lambda x: int(x["q"]))
        if not valid_items:
            raise AgentError("扫描结果里没有可作答的选择题")
        bank = self.bank
        settings = dict(self.config.ai)
        ai_ready = self.config.ai_ready()
        cutoff = float(self.config.agent.get("fuzzy_cutoff") or 0.93)
        pause_ms = int(self.config.agent.get("ai_pause_ms") or 0)
        self._update_meta(rid, status="solving", mode=mode)
        self.emit("stage", {"stage": "solve", "status": "started", "run_id": rid, "total": len(valid_items), "mode": mode, "ai_ready": ai_ready})
        answers: dict[str, str] = {}
        items: list[dict[str, Any]] = []
        unsolved: list[dict[str, Any]] = []
        counts = {"bank": 0, "ai": 0, "unsolved": 0}
        learned_added = 0
        learned_updated = 0
        ai_fatal: str | None = None
        for it in valid_items:
            if self.cancel_event.is_set():
                self._update_meta(rid, status="cancelled")
                raise CancelledError("解题已取消")
            q = int(it["q"])
            stem = str(it.get("text") or "")
            options = [str(o) for o in it.get("options") or []]
            rec: dict[str, Any] | None = None
            # 1) Local question bank (exact stem, then cautious fuzzy).
            if mode != "ai_only" and bank is not None:
                entry = bank.lookup(stem, options, cutoff=cutoff, allow_fuzzy=True)
                if entry:
                    target = norm(entry["pick"])
                    idx = next((i for i, o in enumerate(options) if norm(option_body(o)) == target or norm(o) == target), -1)
                    if idx >= 0:
                        rec = {
                            "answer": chr(65 + idx), "pick": option_body(options[idx]), "option": options[idx],
                            "explanation": entry.get("explanation") or "", "mnemonic": entry.get("mnemonic") or "",
                            "source": "bank", "model": None, "confidence": 1.0 if entry.get("match") == "exact" else entry.get("score"),
                            "match": entry.get("match"), "paper_id": entry.get("paper_id"), "bank_q": entry.get("q"),
                        }
            # 1b) Answers learned from AI in earlier runs are now part of the
            # local question bank.  Prefer them over another network call and
            # keep working offline / in bank_only mode.
            if rec is None and mode != "ai_only":
                learned = self.questions.lookup_choice(stem, options)
                if learned is not None:
                    rec = {
                        "answer": learned["answer"],
                        "pick": learned["pick"],
                        "option": learned.get("option") or learned["pick"],
                        "explanation": learned.get("explanation") or "",
                        "mnemonic": learned.get("mnemonic") or "",
                        "source": "ai-cache",
                        "model": learned.get("model") or None,
                        "confidence": learned.get("confidence"),
                        "match": "learned-exact",
                    }
            # 2) AI for anything not covered by the bank.
            if rec is None and mode != "bank_only":
                if ai_fatal:
                    unsolved.append({"q": q, "stem": stem, "reason": f"AI 不可用：{ai_fatal}"})
                elif not ai_ready:
                    unsolved.append({"q": q, "stem": stem, "reason": "AI 未配置：请在设置中填写 API Key 与模型"})
                else:
                    try:
                        got = self.ai_solver(stem, options, settings, self.ai_cache, use_cache=use_cache)
                        letter = str(got.get("answer") or "").upper()[:1]
                        idx = ord(letter) - 65 if letter else -1
                        if idx < 0 or idx >= len(options):
                            raise AIError(f"AI 返回的选项 {letter or '?'} 超出范围", fatal=False)
                        rec = {
                            "answer": letter, "pick": option_body(options[idx]), "option": options[idx],
                            "explanation": got.get("explanation") or "", "mnemonic": got.get("mnemonic") or "",
                            "source": got.get("source") or "ai", "model": got.get("model") or settings.get("model"),
                            "confidence": got.get("confidence"), "match": "ai",
                        }
                        # Every successful AI answer becomes durable bank data,
                        # not merely a run artifact or an invisible cache entry.
                        try:
                            _, action = self.questions.record_ai_choice(stem, options, rec)
                        except Exception as exc:
                            raise AIError(f"AI 已给出答案，但写入题库失败：{exc}", fatal=False) from exc
                        if action == "added":
                            learned_added += 1
                        elif action in {"updated", "enriched"}:
                            learned_updated += 1
                        if pause_ms:
                            time.sleep(pause_ms / 1000.0)
                    except AIError as exc:
                        unsolved.append({"q": q, "stem": stem, "reason": str(exc)})
                        if exc.fatal:
                            ai_fatal = str(exc)
                        rec = None
                    except Exception as exc:
                        unsolved.append({"q": q, "stem": stem, "reason": f"AI 调用异常：{exc}"})
                        rec = None
            if rec is None:
                if not unsolved or unsolved[-1].get("q") != q:
                    unsolved.append({"q": q, "stem": stem, "reason": "题库未命中，且未启用 AI" if mode == "bank_only" else "未能解出"})
                counts["unsolved"] += 1
                self.emit("solve_progress", {
                    "run_id": rid, "q": q, "total": len(valid_items), "status": "unsolved",
                    "reason": unsolved[-1]["reason"], "source": "none",
                })
                continue
            answers[str(q)] = rec["answer"]
            item = {"q": q, "stem": stem, "options": options, **rec}
            items.append(item)
            if rec["source"] == "bank":
                counts["bank"] += 1
            else:
                counts["ai"] += 1
            self.emit("solve_progress", {
                "run_id": rid, "q": q, "total": len(valid_items), "status": "solved",
                "source": rec["source"], "answer": rec["answer"], "pick": rec["pick"], "option": rec["option"],
                "explanation": rec.get("explanation") or "", "mnemonic": rec.get("mnemonic") or "",
                "match": rec.get("match"), "confidence": rec.get("confidence"),
                "stem": stem[:160],
            })
        title = f"TTLX 智能练习 {rid}"
        doc = {
            "run_id": rid, "paper": title, "generated_at": _now(), "mode": mode,
            "answers": answers, "items": items, "unsolved": unsolved,
            "stats": {"total": len(valid_items), **counts},
        }
        _write_json(d / "answers.json", doc)
        if learned_added or learned_updated:
            self.emit("questions_updated", self.questions.stats())
        ready = len(unsolved) == 0 and len(items) == len(valid_items)
        self._update_meta(rid, status="solved" if ready else "needs_attention", solve_stats=doc["stats"])
        summary = {
            "run_id": rid, "stats": doc["stats"], "ready_to_answer": ready,
            "unsolved": [{"q": u["q"], "reason": u["reason"]} for u in unsolved],
            "answers_file": str(d / "answers.json"),
            "questions_added": learned_added,
            "questions_updated": learned_updated,
            "questions_total": self.questions.stats().get("total", 0),
        }
        self.emit("stage", {"stage": "solve", "status": "finished", **summary})
        return summary

    # ------------------------------------------------------------------ answer
    def _write_legacy_log(self, path: Path, entries: list[dict[str, Any]]) -> None:
        lines: list[str] = []
        for e in entries:
            if e.get("status") == "CLICKED":
                opt = str(e.get("option") or "").replace(",", " ").replace("\n", " ")
                lines.append(f"{e.get('seq', 0)},CLICKED,{e.get('letter', '')},'{opt}',{e.get('file', '')}")
            else:
                stem = str(e.get("stem") or e.get("message") or "").replace(",", " ").replace("\n", " ")[:80]
                lines.append(f"-,{e.get('status', 'ERROR')},,,{stem}")
        path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8-sig")

    def answer(
        self,
        run_id: str | None = None,
        answers_file: str | None = None,
        *,
        allow_partial: bool = False,
        paper_dir: str | None = None,
    ) -> dict[str, Any]:
        self._ensure_guard_inactive()
        rid = run_id or self.current_run_id
        d = self._run_dir(rid)
        scan = self._load_scan(rid)
        if answers_file:
            answers_doc = _read_json(Path(answers_file))
        else:
            answers_doc = self._load_answers(rid)
        answers = answers_doc.get("answers") or {}
        self._update_meta(rid, status="answering")
        self.emit("stage", {"stage": "answer", "status": "started", "run_id": rid})
        prior = self._prior_mapping()

        def on_progress(p: dict[str, Any]) -> None:
            self.emit("answer_progress", {"run_id": rid, **p})

        try:
            result = self.backend.answer(
                scan, answers, paper_dir=paper_dir, progress_cb=on_progress, cancel_event=self.cancel_event,
                allow_partial=allow_partial,
            )
        except CancelledError:
            self._update_meta(rid, status="cancelled")
            raise
        result = dict(result)
        result["prior_mapping"] = prior
        result["run_id"] = rid
        _write_json(d / "answer-run.json", result)
        self._write_legacy_log(d / "answer-run.log", result.get("entries") or [])
        self._update_meta(rid, status="answered", clicked=result.get("clicked"), mapped=result.get("mapped"), handled=result.get("handled"))
        summary = {k: v for k, v in result.items() if k not in {"entries", "prior_mapping"}}
        self.emit("stage", {"stage": "answer", "status": "finished", "run_id": rid, **summary})
        verification = self.verify(rid)
        return {"answer": summary, "verify": verification}

    # ------------------------------------------------------------------ verify
    def verify(self, run_id: str | None = None) -> dict[str, Any]:
        rid = run_id or self.current_run_id
        d = self._run_dir(rid)
        scan = self._load_scan(rid)
        answers_doc = self._load_answers(rid)
        answer_path = d / "answer-run.json"
        paper_dir = ""
        saved: dict[str, SavedRecord] = {}
        saved_error = ""
        if answer_path.exists():
            answer_doc = _read_json(answer_path)
            paper_dir = str(answer_doc.get("paper_dir") or "")
            if paper_dir:
                saved, saved_error = self._read_saved(paper_dir)
            else:
                saved_error = "没有记录落盘目录"
            result = verify_with_log(
                scan, answers_doc, answer_doc, saved,
                prior_mapping=answer_doc.get("prior_mapping") or {}, paper_dir=paper_dir, saved_error=saved_error,
            )
        else:
            try:
                paper_dir = str(self.backend.latest_paper_dir())
            except Exception as exc:
                paper_dir = ""
                saved_error = str(exc)
            if paper_dir:
                saved, saved_error = self._read_saved(paper_dir)
            result = verify_approximate(scan, answers_doc, saved, paper_dir=paper_dir)
            if saved_error:
                result["saved_error"] = saved_error
        result["run_id"] = rid
        result["saved"] = saved_as_dict(saved)
        result["verified_at"] = _now()
        _write_json(d / "verify.json", result)
        self._update_meta(rid, status="verified" if result.get("ok") else "verify_incomplete", verify_ok=bool(result.get("ok")))
        self.emit("verify_result", result)
        return result

    # ------------------------------------------------------------------ report
    def report(self, run_id: str | None = None) -> dict[str, Any]:
        rid = run_id or self.current_run_id
        d = self._run_dir(rid)
        scan = self._load_scan(rid)
        answers_doc = self._load_answers(rid)
        verify_result = _read_json(d / "verify.json") if (d / "verify.json").exists() else None
        meta = _read_json(d / "run.json") if (d / "run.json").exists() else {}
        title = f"TTLX Studio 练习报告 · {rid}"
        md = build_report(
            title=title, scan=scan, answers_doc=answers_doc, verify_result=verify_result,
            meta={"run_id": rid, "mode": answers_doc.get("mode") or meta.get("mode")},
        )
        path = d / "report.md"
        path.write_text(md, encoding="utf-8-sig")
        self._update_meta(rid, report_path=str(path))
        out = {"run_id": rid, "path": str(path), "markdown": md, "bytes": len(md.encode("utf-8"))}
        self.emit("report_ready", {"run_id": rid, "path": str(path), "bytes": out["bytes"]})
        return out

    # ------------------------------------------------------------------ full pipeline
    def run(
        self,
        total: int | None = None,
        mode: str | None = None,
        auto_answer: bool | None = None,
        *,
        paper_dir: str | None = None,
    ) -> dict[str, Any]:
        total = int(total if total is not None else self.config.client.get("default_total", 70))
        mode = mode or str(self.config.agent.get("mode") or "bank_first")
        if auto_answer is None:
            auto_answer = bool(self.config.agent.get("auto_answer", True))
        rid = self._new_run(total, mode)
        self.emit("run_started", {"run_id": rid, "total": total, "mode": mode, "auto_answer": bool(auto_answer), "started_at": _now()})
        try:
            scan_res = self.scan(total, rid)
            if scan_res["valid"] == 0:
                raise AgentError("没有扫描到任何选择题，请确认客户端停留在选择题练习界面")
            solve_res = self.solve(rid, mode)
            if not solve_res["ready_to_answer"]:
                rep = self.report(rid)
                status = "needs_attention"
                msg = f"还有 {len(solve_res['unsolved'])} 道题未解出，为避免误答已停止，未点击任何选项。请配置 AI 或补充题库后重试。"
                self._update_meta(rid, status=status, message=msg)
                out = {"ok": False, "run_id": rid, "status": status, "message": msg, "scan": scan_res, "solve": solve_res, "report_path": rep["path"]}
                self.emit("run_finished", out)
                return out
            if not auto_answer:
                rep = self.report(rid)
                msg = "扫描与解题已完成（未作答模式）"
                self._update_meta(rid, status="solved", message=msg)
                out = {"ok": True, "run_id": rid, "status": "solved", "message": msg, "scan": scan_res, "solve": solve_res, "report_path": rep["path"]}
                self.emit("run_finished", out)
                return out
            ans = self.answer(rid, paper_dir=paper_dir)
            verify = ans["verify"]
            rep = self.report(rid)
            status = "verified" if verify.get("ok") else "verify_incomplete"
            msg = verify.get("message") or ""
            self._update_meta(rid, status=status, message=msg)
            out = {
                "ok": bool(verify.get("ok")), "run_id": rid, "status": status, "message": msg,
                "scan": scan_res, "solve": solve_res, "answer": ans["answer"], "verify": {
                    k: v for k, v in verify.items() if k not in {"statuses", "saved"}
                },
                "report_path": rep["path"],
            }
            self.emit("run_finished", out)
            return out
        except CancelledError:
            msg = "任务已取消"
            self._update_meta(rid, status="cancelled", message=msg)
            out = {"ok": False, "run_id": rid, "status": "cancelled", "message": msg}
            self.emit("run_finished", out)
            return out
        except Exception as exc:
            msg = str(exc)
            self._update_meta(rid, status="error", message=msg)
            self.emit("run_finished", {"ok": False, "run_id": rid, "status": "error", "message": msg})
            raise
