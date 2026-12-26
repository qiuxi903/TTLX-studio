"""Configuration management (stored in data/config.json)."""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path
from typing import Any

from .paths import config_file

DEFAULTS: dict[str, Any] = {
    "ai": {
        "provider": "deepseek",
        "base_url": "https://api.deepseek.com/v1",
        "api_key": "",
        "model": "deepseek-chat",
        "temperature": 0.1,
        "timeout": 60,
        "max_retries": 2,
    },
    "client": {
        "process_name": "TTStuentExam",
        "install_dir": r"C:\Program Files (x86)\湖北省技能高考天天乐学学生端",
        "answer_root": r"C:\ProgramData\TTLXData\Exercise",
        "left_panel_width": 377,
        "default_total": 70,
        "wait_ms": 500,
        "poll_ms": 180,
        "stable_reads": 3,
        "min_settle_ms": 850,
        "max_wait_ms": 5000,
        "key_delay_ms": 320,
        # Fast keyboard traversal used by scan(): one anchor click, then F2.
        "scan_poll_ms": 60,
        "scan_stable_reads": 2,
        "scan_min_settle_ms": 160,
        "scan_max_wait_ms": 3000,
        "scan_anchor_wait_ms": 300,
    },
    "agent": {
        "mode": "bank_first",
        "auto_answer": True,
        "fuzzy_cutoff": 0.93,
        "ai_pause_ms": 0,
    },
    "mysql": {
        "host": "127.0.0.1",
        "port": 6033,
        "fallback_port": 3306,
        "user": "root",
        "password": "",
        "database": "db_bus",
    },
}


def _deep_merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


class Config:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else config_file()
        self.data: dict[str, Any] = copy.deepcopy(DEFAULTS)
        self.load()

    def load(self) -> None:
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8-sig"))
                self.data = _deep_merge(DEFAULTS, raw if isinstance(raw, dict) else {})
            except Exception:
                self.data = copy.deepcopy(DEFAULTS)
        self._apply_env()

    def _apply_env(self) -> None:
        ai = self.data["ai"]
        if os.environ.get("TTLX_AI_API_KEY"):
            ai["api_key"] = os.environ["TTLX_AI_API_KEY"]
        elif not ai.get("api_key") and os.environ.get("DEEPSEEK_API_KEY"):
            ai["api_key"] = os.environ["DEEPSEEK_API_KEY"]
        if os.environ.get("TTLX_AI_BASE_URL"):
            ai["base_url"] = os.environ["TTLX_AI_BASE_URL"]
        if os.environ.get("TTLX_AI_MODEL"):
            ai["model"] = os.environ["TTLX_AI_MODEL"]

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    @property
    def ai(self) -> dict[str, Any]:
        return self.data["ai"]

    @property
    def client(self) -> dict[str, Any]:
        return self.data["client"]

    @property
    def agent(self) -> dict[str, Any]:
        return self.data["agent"]

    def public(self) -> dict[str, Any]:
        """Config safe to send to the UI: never exposes the stored API key."""
        out = copy.deepcopy(self.data)
        key = out["ai"].pop("api_key", "")
        out["ai"]["api_key_set"] = bool(key)
        out["ai"]["api_key_hint"] = (key[:3] + "…" + key[-4:]) if len(key) > 10 else ("已保存" if key else "")
        return out

    def update(self, patch: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(patch, dict):
            return self.public()
        patch = copy.deepcopy(patch)
        ai_patch = patch.get("ai") or {}
        if isinstance(ai_patch, dict):
            key = ai_patch.get("api_key")
            if ai_patch.pop("clear_api_key", False):
                self.ai["api_key"] = ""
            elif key and set(str(key)) != {"•"} and str(key) not in {"已保存", "********"}:
                self.ai["api_key"] = str(key).strip()
            # Never let a blank/masked field overwrite the stored secret in the merge below.
            ai_patch.pop("api_key", None)
            ai_patch.pop("api_key_set", None)
            ai_patch.pop("api_key_hint", None)
        self.data = _deep_merge(self.data, patch)
        self.save()
        return self.public()

    def ai_ready(self) -> bool:
        ai = self.ai
        if not str(ai.get("model") or "").strip():
            return False
        if str(ai.get("api_key") or "").strip():
            return True
        base = str(ai.get("base_url") or "")
        return any(h in base for h in ("127.0.0.1", "localhost", "::1"))
