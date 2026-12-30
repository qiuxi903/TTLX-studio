"""JSON-lines bridge between the Rust desktop UI and the Python agent.

stdin : one JSON request per line  {"id": 1, "cmd": "status", "params": {...}}
stdout: events  {"type": "event", "event": "scan_progress", "data": {...}}
        replies {"type": "response", "id": 1, "ok": true, "data": {...}}
All protocol output is UTF-8; diagnostics go to data/bridge.log.
"""

from __future__ import annotations

import json
import os
import queue
import sys
import threading
import traceback
from datetime import datetime
from pathlib import Path
from typing import Any

from . import __version__
from .agent import Agent, AgentError
from .ai import AIError
from .automation import AnswerError, AutomationError, CancelledError
from .paths import data_dir


class Bridge:
    def __init__(self, agent: Agent | None = None):
        self.write_lock = threading.Lock()
        self.agent = agent or Agent(emit=self.emit)
        self.agent.emit = self.emit
        self.jobs: "queue.Queue[dict[str, Any] | None]" = queue.Queue()
        self.worker: threading.Thread | None = None
        self.log_path = data_dir() / "bridge.log"

    def log(self, message: str) -> None:
        try:
            with self.log_path.open("a", encoding="utf-8") as f:
                f.write(f"[{datetime.now().isoformat(timespec='seconds')}] {message}\n")
        except Exception:
            pass

    def _send(self, obj: dict[str, Any]) -> None:
        line = json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n"
        with self.write_lock:
            try:
                sys.stdout.write(line)
                sys.stdout.flush()
            except Exception:
                pass

    def emit(self, event: str, payload: dict[str, Any]) -> None:
        self._send({"type": "event", "event": event, "data": payload})

    def respond(self, rid: Any, ok: bool, data: Any = None, error: str = "", code: str = "") -> None:
        msg: dict[str, Any] = {"type": "response", "id": rid, "ok": ok}
        if ok:
            msg["data"] = data
        else:
            msg["error"] = {"message": error, "code": code or "error"}
        self._send(msg)

    def dispatch(self, cmd: str, params: dict[str, Any]) -> Any:
        a = self.agent
        if cmd == "status":
            return a.status()
        if cmd == "get_config":
            return a.get_config()
        if cmd == "save_config":
            return a.save_config(params.get("patch") or params)
        if cmd == "test_ai":
            return a.test_ai(params.get("settings") or params)
        if cmd == "ai_config":
            return a.ai_config()
        if cmd == "ai_site_save":
            return a.ai_site_save(params.get("site") or params)
        if cmd == "ai_site_delete":
            return a.ai_site_delete(str(params.get("site_id") or ""))
        if cmd == "ai_site_activate":
            return a.ai_site_activate(str(params.get("site_id") or ""))
        if cmd == "ai_key_add":
            return a.ai_key_add(str(params.get("site_id") or ""), str(params.get("name") or ""), str(params.get("key") or ""))
        if cmd == "ai_key_delete":
            return a.ai_key_delete(str(params.get("site_id") or ""), str(params.get("key_id") or ""))
        if cmd == "ai_key_activate":
            return a.ai_key_activate(str(params.get("site_id") or ""), str(params.get("key_id") or ""))
        if cmd == "ai_key_rename":
            return a.ai_key_rename(str(params.get("site_id") or ""), str(params.get("key_id") or ""), str(params.get("name") or ""))
        if cmd == "ai_model_add":
            return a.ai_model_add(
                str(params.get("site_id") or ""), str(params.get("model_id") or ""), str(params.get("name") or ""),
                params.get("price_in") or 0, params.get("price_out") or 0,
            )
        if cmd == "ai_model_delete":
            return a.ai_model_delete(str(params.get("site_id") or ""), str(params.get("model_id") or ""))
        if cmd == "ai_model_activate":
            return a.ai_model_activate(str(params.get("site_id") or ""), str(params.get("model_id") or ""))
        if cmd == "ai_models_fetch":
            return a.ai_models_fetch(params.get("site_id") or None, params.get("key_id") or None)
        if cmd == "ai_calls":
            return a.ai_calls(int(params.get("limit") or 60), int(params.get("offset") or 0), str(params.get("purpose") or ""))
        if cmd == "ai_stats":
            return a.ai_stats()
        if cmd == "ai_call_detail":
            return a.ai_call_detail(str(params.get("call_id") or ""))
        if cmd == "ai_calls_clear":
            return a.ai_calls_clear()
        if cmd == "get_bank":
            return a.get_bank()
        if cmd == "get_questions":
            return a.get_questions(
                query=str(params.get("query") or ""),
                kind=str(params.get("kind") or "all"),
                page=int(params.get("page") or 1),
                page_size=int(params.get("page_size") or 50),
            )
        if cmd == "update_question":
            return a.update_question(str(params.get("id") or ""), params.get("patch") or {})
        if cmd == "delete_questions":
            return a.delete_questions(params.get("ids") or None, all_matching=params.get("all_matching") if isinstance(params.get("all_matching"), dict) else None)
        if cmd == "export_questions":
            return a.export_questions(kind=str(params.get("kind") or "all"), output=params.get("output") or None, ids=params.get("ids") or None)
        if cmd == "import_questions":
            return a.import_questions(params.get("document") if "document" in params else params.get("path"), replace=bool(params.get("replace", False)))
        if cmd == "storage_info":
            return a.storage_info()
        if cmd == "backup_storage":
            return a.backup_storage(str(params.get("label") or "manual"))
        if cmd == "list_backups":
            return {"backups": a.list_backups()}
        if cmd == "restore_storage":
            return a.restore_storage(str(params.get("backup") or ""))
        if cmd == "rebuild_bank":
            return a.rebuild_bank()
        if cmd == "list_runs":
            return a.list_runs(int(params.get("limit") or 20))
        if cmd == "scan":
            return a.scan(total=params.get("total"), run_id=params.get("run_id"))
        if cmd == "solve":
            return a.solve(run_id=params.get("run_id"), mode=params.get("mode"), use_cache=bool(params.get("use_cache", True)))
        if cmd == "answer":
            return a.answer(
                run_id=params.get("run_id"), answers_file=params.get("answers_file"),
                allow_partial=bool(params.get("allow_partial", False)), paper_dir=params.get("paper_dir") or None,
            )
        if cmd == "verify":
            return a.verify(run_id=params.get("run_id"))
        if cmd == "report":
            return a.report(run_id=params.get("run_id"))
        if cmd == "run":
            return a.run(
                total=params.get("total"), mode=params.get("mode"), auto_answer=params.get("auto_answer"),
                paper_dir=params.get("paper_dir") or None,
            )
        if cmd == "edge_guard_start":
            return a.edge_guard_start()
        if cmd == "edge_guard_stop":
            return a.edge_guard_stop()
        if cmd == "edge_guard_status":
            return a.edge_guard_status()
        if cmd == "codec_open":
            return a.codec_open(str(params.get("path") or ""))
        if cmd == "codec_encode":
            return a.codec_encode(str(params.get("target") or ""), str(params.get("text") or ""), params.get("edit_path") or None)
        if cmd == "wlks_status":
            return a.wlks_status()
        if cmd == "wlks_read_question":
            return a.wlks_read_question()
        if cmd == "wlks_guide":
            return a.wlks_guide(params.get("question_id") or None)
        if cmd == "wlks_apply_all":
            return a.wlks_apply_all(params.get("question_id") or None, bool(params.get("confirm", False)))
        if cmd == "wlks_run_sql":
            return a.wlks_run_sql(str(params.get("sql") or ""), params.get("question_id") or None)
        if cmd == "wlks_ai_analyze":
            return a.wlks_ai_analyze(params.get("question_id") or None)
        if cmd == "wlks_ai_apply":
            return a.wlks_ai_apply(params.get("question_id") or None, bool(params.get("confirm", False)))
        if cmd == "wlks_solve":
            return a.wlks_solve(params.get("question_id") or None, params.get("mode") or None)
        if cmd == "wlks_verify":
            return a.wlks_verify(params.get("question_id") or None, params.get("apply_result") or None)
        if cmd == "wlks_report":
            return a.wlks_report(params.get("question_id") or None, params.get("apply_result") or None, params.get("verification") or None)
        raise AgentError(f"未知命令: {cmd}")

    def _worker(self) -> None:
        while True:
            req = self.jobs.get()
            if req is None:
                return
            rid = req.get("id")
            cmd = str(req.get("cmd") or "")
            params = req.get("params") or {}
            self.agent.reset_cancel()
            try:
                data = self.dispatch(cmd, params if isinstance(params, dict) else {})
                self.respond(rid, True, data)
            except CancelledError as exc:
                self.respond(rid, False, error=str(exc) or "任务已取消", code="cancelled")
            except (AgentError, AutomationError, AnswerError, AIError, FileNotFoundError, ValueError) as exc:
                self.log(f"{cmd} failed: {exc}")
                self.respond(rid, False, error=str(exc), code=type(exc).__name__)
            except Exception as exc:
                self.log(f"{cmd} crashed:\n{traceback.format_exc()}")
                self.respond(rid, False, error=f"{type(exc).__name__}: {exc}", code="internal_error")

    def serve(self) -> int:
        self.log(f"bridge start pid={os.getpid()} version={__version__}")
        self.worker = threading.Thread(target=self._worker, name="ttlx-agent-worker", daemon=True)
        self.worker.start()
        self.emit("ready", {"version": __version__, "pid": os.getpid()})
        try:
            for raw in sys.stdin:
                line = raw.strip()
                if not line:
                    continue
                try:
                    req = json.loads(line)
                except Exception as exc:
                    self.respond(None, False, error=f"非法 JSON 请求: {exc}", code="bad_request")
                    continue
                if not isinstance(req, dict):
                    self.respond(None, False, error="请求必须是 JSON 对象", code="bad_request")
                    continue
                rid = req.get("id")
                cmd = str(req.get("cmd") or "")
                if cmd == "cancel":
                    self.agent.cancel()
                    self.respond(rid, True, {"cancelled": True})
                    continue
                if cmd == "ping":
                    self.respond(rid, True, {"pong": True, "version": __version__})
                    continue
                if cmd == "shutdown":
                    self.respond(rid, True, {"bye": True})
                    break
                self.jobs.put(req)
        finally:
            self.jobs.put(None)
            try:
                self.agent.shutdown()
            except Exception:
                self.log(f"shutdown cleanup failed:\n{traceback.format_exc()}")
            if self.worker is not None:
                self.worker.join(timeout=5)
        self.log("bridge exit")
        return 0


def main() -> int:
    try:
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")
        sys.stdout.reconfigure(encoding="utf-8", errors="replace", newline="\n")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    return Bridge().serve()


if __name__ == "__main__":
    raise SystemExit(main())
