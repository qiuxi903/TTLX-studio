"""Configuration management (stored in data/config.json).

v1.6.0: the ``ai`` section now supports multiple AI sites.  Each site has its
own base URL, key list, model list and default selections.  The legacy flat
fields (``provider`` / ``base_url`` / ``api_key`` / ``model`` ...) are kept in
sync with the active site so older code and tests that read ``config.ai`` keep
working unchanged.
"""

from __future__ import annotations

import copy
import json
import os
import uuid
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
        "stream": True,
        "active_site": "",
        "sites": [],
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


def _hint(key: str) -> str:
    return (key[:3] + "…" + key[-4:]) if len(key) > 10 else ("已保存" if key else "")


def _new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def _new_site(name: str = "新站点", *, provider: str = "custom", base_url: str = "") -> dict[str, Any]:
    return {
        "id": _new_id("site"),
        "name": name,
        "provider": provider,
        "base_url": base_url,
        "keys": [],
        "active_key": "",
        "models": [],
        "default_model": "",
        "temperature": 0.1,
        "timeout": 60,
        "max_retries": 2,
        "stream": True,
    }


class Config:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else config_file()
        self.data: dict[str, Any] = copy.deepcopy(DEFAULTS)
        self.load()

    # ------------------------------------------------------------------ loading
    def load(self) -> None:
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8-sig"))
                self.data = _deep_merge(DEFAULTS, raw if isinstance(raw, dict) else {})
            except Exception:
                self.data = copy.deepcopy(DEFAULTS)
        self._ensure_ai_sites()
        self._sync_ai_flat()
        self._apply_env()

    def _ensure_ai_sites(self) -> None:
        ai = self.data.setdefault("ai", copy.deepcopy(DEFAULTS["ai"]))
        sites = ai.get("sites")
        if not isinstance(sites, list) or not sites:
            # Migrate the old single-site configuration into the first site.
            legacy = {
                "provider": str(ai.get("provider") or "deepseek"),
                "base_url": str(ai.get("base_url") or ""),
                "api_key": str(ai.get("api_key") or ""),
                "model": str(ai.get("model") or ""),
                "temperature": ai.get("temperature", 0.1),
                "timeout": ai.get("timeout", 60),
                "max_retries": ai.get("max_retries", 2),
                "stream": ai.get("stream", True),
            }
            site = _new_site("默认站点", provider=legacy["provider"], base_url=legacy["base_url"])
            site["id"] = "default"
            site["temperature"] = legacy["temperature"]
            site["timeout"] = legacy["timeout"]
            site["max_retries"] = legacy["max_retries"]
            site["stream"] = bool(legacy["stream"])
            if legacy["api_key"]:
                site["keys"].append({"id": "key-default", "name": "主 Key", "key": legacy["api_key"]})
                site["active_key"] = "key-default"
            if legacy["model"]:
                site["models"].append({"id": legacy["model"], "name": legacy["model"], "price_in": 0.0, "price_out": 0.0})
                site["default_model"] = legacy["model"]
            ai["sites"] = [site]
            ai["active_site"] = site["id"]
        # Normalise every site (also for partially edited config files).
        for site in ai["sites"]:
            if not isinstance(site, dict):
                continue
            site.setdefault("id", _new_id("site"))
            site.setdefault("name", site.get("base_url") or "未命名站点")
            site.setdefault("provider", "custom")
            site.setdefault("base_url", "")
            site.setdefault("keys", [])
            site.setdefault("active_key", "")
            site.setdefault("models", [])
            site.setdefault("default_model", "")
            site.setdefault("temperature", 0.1)
            site.setdefault("timeout", 60)
            site.setdefault("max_retries", 2)
            site.setdefault("stream", True)
            site["keys"] = [k for k in site["keys"] if isinstance(k, dict)]
            for k in site["keys"]:
                k.setdefault("id", _new_id("key"))
                k.setdefault("name", "Key")
                k.setdefault("key", "")
            site["models"] = [m for m in site["models"] if isinstance(m, dict) and m.get("id")]
            for m in site["models"]:
                m.setdefault("name", m["id"])
                try:
                    m["price_in"] = float(m.get("price_in") or 0.0)
                except (TypeError, ValueError):
                    m["price_in"] = 0.0
                try:
                    m["price_out"] = float(m.get("price_out") or 0.0)
                except (TypeError, ValueError):
                    m["price_out"] = 0.0
        active = str(ai.get("active_site") or "")
        if active not in {s.get("id") for s in ai["sites"] if isinstance(s, dict)}:
            ai["active_site"] = ai["sites"][0]["id"]

    def _active_site(self) -> dict[str, Any] | None:
        ai = self.data.get("ai") or {}
        active = str(ai.get("active_site") or "")
        for site in ai.get("sites") or []:
            if isinstance(site, dict) and str(site.get("id") or "") == active:
                return site
        sites = ai.get("sites") or []
        return sites[0] if sites and isinstance(sites[0], dict) else None

    def _sync_ai_flat(self) -> None:
        """Mirror the active site/key/model into the legacy flat fields."""
        ai = self.data.setdefault("ai", copy.deepcopy(DEFAULTS["ai"]))
        site = self._active_site()
        if not site:
            return
        keys = site.get("keys") or []
        active_key = next((k for k in keys if k.get("id") == site.get("active_key")), None)
        if active_key is None and keys:
            active_key = keys[0]
        models = site.get("models") or []
        model_id = str(site.get("default_model") or "")
        if not model_id or not any(m.get("id") == model_id for m in models):
            model_id = str(models[0].get("id")) if models else ""
            site["default_model"] = model_id
        ai["provider"] = str(site.get("provider") or "custom")
        ai["base_url"] = str(site.get("base_url") or "")
        ai["api_key"] = str((active_key or {}).get("key") or "")
        ai["model"] = model_id
        ai["temperature"] = site.get("temperature", 0.1)
        ai["timeout"] = site.get("timeout", 60)
        ai["max_retries"] = site.get("max_retries", 2)
        ai["stream"] = bool(site.get("stream", True))
        ai["active_site"] = site.get("id") or ""
        active_model = next((m for m in models if isinstance(m, dict) and m.get("id") == model_id), {})
        ai["price_in"] = float(active_model.get("price_in") or 0.0)
        ai["price_out"] = float(active_model.get("price_out") or 0.0)
        if active_key is not None:
            site["active_key"] = active_key.get("id") or ""

    def _apply_env(self) -> None:
        """Apply optional environment overrides to the active site."""
        ai = self.data["ai"]
        env_key = os.environ.get("TTLX_AI_API_KEY") or ("" if ai.get("api_key") else os.environ.get("DEEPSEEK_API_KEY", ""))
        env_base = os.environ.get("TTLX_AI_BASE_URL", "")
        env_model = os.environ.get("TTLX_AI_MODEL", "")
        if not (env_key or env_base or env_model):
            return
        site = self._active_site()
        if site is None:
            return
        if env_base:
            site["base_url"] = env_base
        if env_model:
            site["default_model"] = env_model
            models = site.setdefault("models", [])
            if not any(isinstance(m, dict) and m.get("id") == env_model for m in models):
                models.append({"id": env_model, "name": env_model, "price_in": 0.0, "price_out": 0.0})
        if env_key:
            keys = site.setdefault("keys", [])
            active = next((k for k in keys if k.get("id") == site.get("active_key")), None)
            if active is None:
                active = {"id": _new_id("key"), "name": "环境变量 Key", "key": env_key}
                keys.append(active)
                site["active_key"] = active["id"]
            else:
                active["key"] = env_key
        self._sync_ai_flat()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    # ------------------------------------------------------------------ properties
    @property
    def ai(self) -> dict[str, Any]:
        return self.data["ai"]

    @property
    def client(self) -> dict[str, Any]:
        return self.data["client"]

    @property
    def agent(self) -> dict[str, Any]:
        return self.data["agent"]

    def ai_site_list(self) -> list[dict[str, Any]]:
        return copy.deepcopy([s for s in (self.ai.get("sites") or []) if isinstance(s, dict)])

    def ai_site(self, site_id: str | None = None) -> dict[str, Any] | None:
        if site_id:
            for s in self.ai.get("sites") or []:
                if isinstance(s, dict) and str(s.get("id")) == str(site_id):
                    return s
            return None
        return self._active_site()

    def ai_settings_for(self, site_id: str | None = None, key_id: str | None = None) -> dict[str, Any]:
        """Flat settings dict for one site (active by default), for API calls."""
        site = self.ai_site(site_id)
        if not site:
            return dict(self.ai)
        keys = site.get("keys") or []
        key = None
        if key_id:
            key = next((k for k in keys if k.get("id") == key_id), None)
        if key is None:
            key = next((k for k in keys if k.get("id") == site.get("active_key")), None)
        if key is None and keys:
            key = keys[0]
        models = site.get("models") or []
        model = str(site.get("default_model") or "")
        if not model or not any(m.get("id") == model for m in models):
            model = str(models[0].get("id")) if models else ""
        return {
            "provider": str(site.get("provider") or "custom"),
            "base_url": str(site.get("base_url") or ""),
            "api_key": str((key or {}).get("key") or ""),
            "model": model,
            "temperature": site.get("temperature", 0.1),
            "timeout": site.get("timeout", 60),
            "max_retries": site.get("max_retries", 2),
            "stream": bool(site.get("stream", True)),
            "site_id": str(site.get("id") or ""),
            "site_name": str(site.get("name") or ""),
            "key_id": str((key or {}).get("id") or ""),
            "price_in": float(next((m for m in models if isinstance(m, dict) and m.get("id") == model), {}).get("price_in") or 0.0),
            "price_out": float(next((m for m in models if isinstance(m, dict) and m.get("id") == model), {}).get("price_out") or 0.0),
        }

    def ai_model_info(self, model_id: str | None = None, site_id: str | None = None) -> dict[str, Any]:
        site = self.ai_site(site_id)
        if not site:
            return {}
        mid = str(model_id if model_id is not None else (site.get("default_model") or ""))
        for m in site.get("models") or []:
            if isinstance(m, dict) and str(m.get("id")) == mid:
                return dict(m)
        return {"id": mid, "name": mid, "price_in": 0.0, "price_out": 0.0}

    # ------------------------------------------------------------------ public / update
    def public(self) -> dict[str, Any]:
        """Config safe to send to the UI: never exposes any stored API key."""
        out = copy.deepcopy(self.data)
        ai = out["ai"]
        key = str(ai.pop("api_key", "") or "")
        ai["api_key_set"] = bool(key)
        ai["api_key_hint"] = _hint(key)
        for site in ai.get("sites") or []:
            if not isinstance(site, dict):
                continue
            for k in site.get("keys") or []:
                if not isinstance(k, dict):
                    continue
                val = str(k.pop("key", "") or "")
                k["api_key_set"] = bool(val)
                k["api_key_hint"] = _hint(val)
        ai["sites"] = [s for s in (ai.get("sites") or []) if isinstance(s, dict)]
        return out

    def ai_public(self) -> dict[str, Any]:
        return self.public()["ai"]

    def update(self, patch: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(patch, dict):
            return self.public()
        patch = copy.deepcopy(patch)
        ai_patch = patch.get("ai") or {}
        site = self._active_site()
        if isinstance(ai_patch, dict):
            # Keep site management separate from the generic config merge; the
            # UI uses the dedicated ai_* commands for keys/models/sites.
            for field in ("sites", "active_site"):
                ai_patch.pop(field, None)
            if ai_patch.pop("clear_api_key", False) and site is not None:
                site["keys"] = []
                site["active_key"] = ""
            key = ai_patch.pop("api_key", None)
            if key and site is not None and set(str(key)) != {"•"} and str(key) not in {"已保存", "********"}:
                key_text = str(key).strip()
                keys = site.setdefault("keys", [])
                active = next((k for k in keys if k.get("id") == site.get("active_key")), None)
                if active is None:
                    active = {"id": _new_id("key"), "name": "主 Key", "key": ""}
                    keys.append(active)
                    site["active_key"] = active["id"]
                active["key"] = key_text
            if site is not None:
                model = ai_patch.pop("model", None)
                if model is not None and str(model).strip():
                    mid = str(model).strip()
                    site["default_model"] = mid
                    models = site.setdefault("models", [])
                    if not any(isinstance(m, dict) and m.get("id") == mid for m in models):
                        models.append({"id": mid, "name": mid, "price_in": 0.0, "price_out": 0.0})
                for field in ("provider", "base_url", "temperature", "timeout", "max_retries", "stream"):
                    if field in ai_patch:
                        site[field] = ai_patch.pop(field)
            for field in ("api_key_set", "api_key_hint"):
                ai_patch.pop(field, None)
        self.data = _deep_merge(self.data, patch)
        self._ensure_ai_sites()
        self._sync_ai_flat()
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

    # ------------------------------------------------------------------ site management
    def ai_site_save(self, payload: dict[str, Any]) -> dict[str, Any]:
        payload = dict(payload or {})
        sites = self.ai.setdefault("sites", [])
        sid = str(payload.get("id") or "").strip()
        site = next((s for s in sites if isinstance(s, dict) and str(s.get("id")) == sid), None) if sid else None
        if site is None:
            site = _new_site()
            if sid:
                site["id"] = sid
            sites.append(site)
        name = str(payload.get("name") or "").strip()
        if name:
            site["name"] = name
        if "provider" in payload:
            site["provider"] = str(payload.get("provider") or "custom").strip() or "custom"
        if "base_url" in payload:
            site["base_url"] = str(payload.get("base_url") or "").strip()
        if not site.get("name"):
            site["name"] = site.get("base_url") or "未命名站点"
        if "temperature" in payload and payload["temperature"] is not None:
            try:
                site["temperature"] = float(payload["temperature"])
            except (TypeError, ValueError):
                pass
        if "timeout" in payload and payload["timeout"] is not None:
            try:
                site["timeout"] = max(5.0, float(payload["timeout"]))
            except (TypeError, ValueError):
                pass
        if "max_retries" in payload and payload["max_retries"] is not None:
            try:
                site["max_retries"] = max(0, int(payload["max_retries"]))
            except (TypeError, ValueError):
                pass
        if "stream" in payload:
            site["stream"] = bool(payload["stream"])
        if "default_model" in payload:
            site["default_model"] = str(payload.get("default_model") or "")
        if "active_key" in payload:
            site["active_key"] = str(payload.get("active_key") or "")
        if not self.ai.get("active_site") or not any(s.get("id") == self.ai.get("active_site") for s in sites):
            self.ai["active_site"] = site["id"]
        if self._active_site() is site:
            self._sync_ai_flat()
        self.save()
        return self.ai_public()

    def ai_site_delete(self, site_id: str) -> dict[str, Any]:
        sites = self.ai.get("sites") or []
        if len(sites) <= 1:
            raise ValueError("至少保留一个 AI 站点")
        kept = [s for s in sites if not (isinstance(s, dict) and str(s.get("id")) == str(site_id))]
        if len(kept) == len(sites):
            raise ValueError(f"找不到站点: {site_id}")
        self.ai["sites"] = kept
        if self.ai.get("active_site") == str(site_id) or not self.ai.get("active_site"):
            self.ai["active_site"] = kept[0]["id"]
        self._sync_ai_flat()
        self.save()
        return self.ai_public()

    def ai_site_activate(self, site_id: str) -> dict[str, Any]:
        site = self.ai_site(site_id) if site_id else None
        if site is None:
            raise ValueError(f"找不到站点: {site_id}")
        if site.get("id") != self.ai.get("active_site"):
            self.ai["active_site"] = site["id"]
        self._sync_ai_flat()
        self.save()
        return self.ai_public()

    def _require_site(self, site_id: str) -> dict[str, Any]:
        site = self.ai_site(site_id)
        if site is None:
            raise ValueError(f"找不到站点: {site_id}")
        return site

    def ai_key_add(self, site_id: str, name: str, key: str) -> dict[str, Any]:
        site = self._require_site(site_id)
        text = str(key or "").strip()
        if not text:
            raise ValueError("API Key 不能为空")
        keys = site.setdefault("keys", [])
        entry = {"id": _new_id("key"), "name": str(name or "").strip() or f"Key {len(keys) + 1}", "key": text}
        keys.append(entry)
        if not site.get("active_key") or not any(k.get("id") == site.get("active_key") for k in keys):
            site["active_key"] = entry["id"]
        if self._active_site() is site:
            self._sync_ai_flat()
        self.save()
        return self.ai_public()

    def ai_key_delete(self, site_id: str, key_id: str) -> dict[str, Any]:
        site = self._require_site(site_id)
        keys = site.get("keys") or []
        kept = [k for k in keys if not (isinstance(k, dict) and str(k.get("id")) == str(key_id))]
        if len(kept) == len(keys):
            raise ValueError(f"找不到 Key: {key_id}")
        site["keys"] = kept
        if site.get("active_key") == str(key_id):
            site["active_key"] = kept[0]["id"] if kept else ""
        if self._active_site() is site:
            self._sync_ai_flat()
        self.save()
        return self.ai_public()

    def ai_key_activate(self, site_id: str, key_id: str) -> dict[str, Any]:
        site = self._require_site(site_id)
        if not any(isinstance(k, dict) and str(k.get("id")) == str(key_id) for k in site.get("keys") or []):
            raise ValueError(f"找不到 Key: {key_id}")
        site["active_key"] = str(key_id)
        if self._active_site() is site:
            self._sync_ai_flat()
        self.save()
        return self.ai_public()

    def ai_key_rename(self, site_id: str, key_id: str, name: str) -> dict[str, Any]:
        site = self._require_site(site_id)
        key = next((k for k in site.get("keys") or [] if isinstance(k, dict) and str(k.get("id")) == str(key_id)), None)
        if key is None:
            raise ValueError(f"找不到 Key: {key_id}")
        key["name"] = str(name or "").strip() or key.get("name") or "Key"
        self.save()
        return self.ai_public()

    def ai_model_add(self, site_id: str, model_id: str, name: str = "", price_in: Any = 0, price_out: Any = 0) -> dict[str, Any]:
        site = self._require_site(site_id)
        mid = str(model_id or "").strip()
        if not mid:
            raise ValueError("模型名称不能为空")
        try:
            pin = float(price_in or 0.0)
        except (TypeError, ValueError):
            pin = 0.0
        try:
            pout = float(price_out or 0.0)
        except (TypeError, ValueError):
            pout = 0.0
        models = site.setdefault("models", [])
        existing = next((m for m in models if isinstance(m, dict) and m.get("id") == mid), None)
        if existing is None:
            existing = {"id": mid, "name": str(name or "").strip() or mid, "price_in": max(0.0, pin), "price_out": max(0.0, pout)}
            models.append(existing)
        else:
            if name:
                existing["name"] = str(name).strip()
            existing["price_in"] = max(0.0, pin)
            existing["price_out"] = max(0.0, pout)
        if not site.get("default_model") or not any(m.get("id") == site.get("default_model") for m in models):
            site["default_model"] = mid
        if self._active_site() is site:
            self._sync_ai_flat()
        self.save()
        return self.ai_public()

    def ai_model_delete(self, site_id: str, model_id: str) -> dict[str, Any]:
        site = self._require_site(site_id)
        models = site.get("models") or []
        kept = [m for m in models if not (isinstance(m, dict) and m.get("id") == str(model_id))]
        if len(kept) == len(models):
            raise ValueError(f"找不到模型: {model_id}")
        site["models"] = kept
        if site.get("default_model") == str(model_id):
            site["default_model"] = kept[0]["id"] if kept else ""
        if self._active_site() is site:
            self._sync_ai_flat()
        self.save()
        return self.ai_public()

    def ai_model_activate(self, site_id: str, model_id: str) -> dict[str, Any]:
        site = self._require_site(site_id)
        if not any(isinstance(m, dict) and m.get("id") == str(model_id) for m in site.get("models") or []):
            raise ValueError(f"找不到模型: {model_id}")
        site["default_model"] = str(model_id)
        if self._active_site() is site:
            self._sync_ai_flat()
        self.save()
        return self.ai_public()

    def ai_models_merge(self, site_id: str, ids: list[str]) -> dict[str, int]:
        site = self._require_site(site_id)
        models = site.setdefault("models", [])
        have = {str(m.get("id")) for m in models if isinstance(m, dict)}
        added = 0
        for raw in ids:
            mid = str(raw or "").strip()
            if not mid or mid in have:
                continue
            models.append({"id": mid, "name": mid, "price_in": 0.0, "price_out": 0.0})
            have.add(mid)
            added += 1
        if not site.get("default_model") and models:
            site["default_model"] = str(models[0].get("id") or "")
        if self._active_site() is site:
            self._sync_ai_flat()
        self.save()
        return {"added": added, "total": len(models)}