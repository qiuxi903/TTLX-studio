"""OpenAI-compatible AI solver (DeepSeek / OpenAI / Ollama / vLLM ...)."""

from __future__ import annotations

import http.client
import json
import re
import socket
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any

from .normalize import norm, option_body, stem_key
from .paths import ai_cache_file, data_dir
from .storage import Database, db_path


class AIError(RuntimeError):
    def __init__(self, message: str, *, fatal: bool = False, status: int | None = None):
        super().__init__(message)
        self.fatal = fatal
        self.status = status


# Reasoning models may spend most of the completion budget before writing the
# final message.  A tiny cap makes a healthy endpoint look like an empty reply.
TEST_MAX_TOKENS = 512
# A long MySQL analysis can legitimately need several thousand output tokens
# after the reasoning phase.  4096 was too small and made the UI repeatedly
# report finish_reason=length even though the model was healthy.
MAX_REASONING_RETRY_TOKENS = 32768


def endpoint_for(base_url: str) -> str:
    base = str(base_url or "").strip().rstrip("/")
    if not base:
        raise AIError("未配置 AI 接口地址", fatal=True)
    if base.endswith("/chat/completions"):
        return base
    if base.endswith("/v1"):
        return base + "/chat/completions"
    return base + "/v1/chat/completions"


def _extract_error(body: bytes) -> str:
    text = body.decode("utf-8", errors="replace").strip()
    try:
        obj = json.loads(text)
        err = obj.get("error")
        if isinstance(err, dict):
            return str(err.get("message") or err)[:400]
        if err:
            return str(err)[:400]
    except Exception:
        pass
    return text[:400] or "空响应"


def chat_completion(messages: list[dict[str, str]], settings: dict[str, Any], *, max_tokens: int = 900) -> tuple[str, dict[str, Any]]:
    """Call ``/chat/completions`` with retries; returns ``(content, meta)``."""
    url = endpoint_for(settings.get("base_url", ""))
    model = str(settings.get("model") or "").strip()
    if not model:
        raise AIError("未配置模型名称", fatal=True)
    key = str(settings.get("api_key") or "").strip()
    timeout = float(settings.get("timeout") or 60)
    retries = max(0, int(settings.get("max_retries") if settings.get("max_retries") is not None else 2))
    payload: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": float(settings.get("temperature") if settings.get("temperature") is not None else 0.1),
        "stream": False,
        "max_tokens": max(1, int(max_tokens)),
    }
    headers = {"Content-Type": "application/json", "Accept": "application/json", "User-Agent": "TTLX-Studio/1.0"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    last_err: AIError | None = None
    started = time.time()
    for attempt in range(retries + 1):
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(url, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
            try:
                obj = json.loads(raw.decode("utf-8"))
            except Exception as exc:
                raise AIError(f"AI 返回的不是合法 JSON: {exc}", fatal=False)
            try:
                choice = obj["choices"][0]
                message = choice["message"]
                content = message.get("content")
            except Exception:
                raise AIError("AI 返回结构异常（缺少 choices[0].message.content）", fatal=False)
            if isinstance(content, list):
                content = "".join(str(p.get("text") or "") for p in content if isinstance(p, dict))
            finish_reason = choice.get("finish_reason")
            has_reasoning = bool(message.get("reasoning_content") or message.get("reasoning"))
            budget = int(payload["max_tokens"])
            text = str(content or "")
            truncated = finish_reason == "length"
            # A reasoning model can return partial final text when the budget
            # runs out (the thinking alone may have used most of it).  Retry
            # with a larger budget in both cases; the old code only retried
            # when the final content was completely empty and would show a
            # half-written MySQL analysis as if it were complete.
            can_grow = attempt < retries and budget < MAX_REASONING_RETRY_TOKENS
            if truncated and can_grow:
                next_budget = min(MAX_REASONING_RETRY_TOKENS, budget * 2)
                if next_budget > budget:
                    payload["max_tokens"] = next_budget
                    last_err = AIError(
                        f"AI 输出达到上限（max_tokens={budget}），正在提高输出上限重试",
                        fatal=False,
                    )
                    # Fall through to the backoff below and retry the request.
                else:
                    truncated = False
            if not (truncated and payload["max_tokens"] > budget):
                if not text.strip():
                    if truncated:
                        why = "推理模型把输出额度用于思考，尚未生成最终回答" if has_reasoning else "模型输出达到上限，没有生成最终回答"
                        raise AIError(
                            f"{why}（finish_reason=length，max_tokens={budget}）；请提高输出上限或改用非推理模型",
                            fatal=False,
                        )
                    why = "（推理模型只返回了思考内容，没有最终回答）" if has_reasoning else ""
                    raise AIError(f"AI 返回了空内容{why}", fatal=False)
                meta = {
                    "model": obj.get("model") or model,
                    "usage": obj.get("usage") or {},
                    "finish_reason": finish_reason,
                    "latency_ms": int((time.time() - started) * 1000),
                    "max_tokens": budget,
                }
                if truncated:
                    meta["truncated"] = True
                return text, meta
        except urllib.error.HTTPError as exc:
            body = b""
            try:
                body = exc.read()
            except Exception:
                pass
            msg = _extract_error(body)
            status = exc.code
            fatal = status in (401, 403, 404)
            if status == 401:
                hint = "API Key 无效或未授权"
            elif status == 403:
                hint = "无权访问该模型/接口"
            elif status == 404:
                hint = "接口地址或模型不存在"
            elif status == 429:
                hint = "请求过于频繁或额度不足"
            else:
                hint = "AI 接口错误"
            last_err = AIError(f"{hint}（HTTP {status}）：{msg}", fatal=fatal, status=status)
            if fatal or attempt >= retries:
                raise last_err
        except urllib.error.URLError as exc:
            reason = exc.reason
            last_err = AIError(f"无法连接 AI 接口 {url}：{reason}", fatal=False)
            if attempt >= retries:
                last_err.fatal = True
                raise last_err
        except (socket.timeout, TimeoutError) as exc:
            last_err = AIError(f"AI 请求超时（{timeout:.0f}s）：{exc}", fatal=False)
            if attempt >= retries:
                last_err.fatal = True
                raise last_err
        except (ConnectionError, http.client.HTTPException) as exc:
            # Some gateways close an idle/rate-limited socket without a
            # response.  urllib normally wraps this in URLError, but an
            # interrupted read can also surface the reset directly.
            last_err = AIError(f"无法连接 AI 接口 {url}：{exc}", fatal=False)
            if attempt >= retries:
                last_err.fatal = True
                raise last_err
        if attempt < retries:
            time.sleep(min(4.0, 0.8 * (2 ** attempt)))
    raise last_err or AIError("AI 调用失败", fatal=True)


def _strip_code_fence(text: str) -> str:
    t = text.strip()
    if t.startswith("```"):
        t = re.sub(r"^```[a-zA-Z]*\s*", "", t)
        t = re.sub(r"\s*```$", "", t)
    return t.strip()


def parse_answer(content: str, options: list[str]) -> dict[str, Any]:
    """Parse the model's JSON answer and validate it against the live options."""
    text = _strip_code_fence(content)
    obj: dict[str, Any] | None = None
    try:
        obj = json.loads(text)
    except Exception:
        m = re.search(r"\{.*\}", text, re.S)
        if m:
            try:
                obj = json.loads(m.group(0))
            except Exception:
                obj = None
    if not isinstance(obj, dict):
        # Tolerate a bare "答案：C" reply, but never guess without a letter.
        m = re.search(
            r"(?:answer|答案)\s*(?:is|是|为)?\s*[:：]?\s*[\"'「【]?\s*([A-D])(?![A-Za-z])",
            text,
            re.I,
        )
        if not m:
            raise AIError("AI 输出无法解析为答案 JSON", fatal=False)
        obj = {"answer": m.group(1), "explanation": text[:400], "mnemonic": ""}
    raw_answer = obj.get("answer")
    if isinstance(raw_answer, bool):
        raw_answer = None
    letter = ""
    if isinstance(raw_answer, (int, float)) and not isinstance(raw_answer, bool):
        idx = int(raw_answer)
        if 0 <= idx < len(options):
            letter = chr(65 + idx)
    else:
        s = str(raw_answer or "").strip()
        m = re.match(r"^([A-Da-d])(?:[.．、\s:：]|$)", s)
        if m:
            letter = m.group(1).upper()
        else:
            target = norm(option_body(s))
            if target:
                for i, opt in enumerate(options):
                    if norm(option_body(opt)) == target:
                        letter = chr(65 + i)
                        break
    if not letter or not ("A" <= letter <= "Z"):
        raise AIError(f"AI 返回的答案不是有效选项字母: {raw_answer!r}", fatal=False)
    idx = ord(letter) - 65
    if idx < 0 or idx >= len(options):
        raise AIError(f"AI 返回的选项 {letter} 超出题目选项范围（共 {len(options)} 项）", fatal=False)
    pick = option_body(options[idx])
    if not norm(pick):
        raise AIError("AI 选择的选项文本为空", fatal=False)
    explanation = str(obj.get("explanation") or obj.get("explain") or obj.get("reason") or "").strip()
    mnemonic = str(obj.get("mnemonic") or obj.get("memo") or obj.get("hook") or "").strip()
    confidence: float | None = None
    try:
        if obj.get("confidence") is not None:
            confidence = max(0.0, min(1.0, float(obj["confidence"])))
    except Exception:
        confidence = None
    return {
        "answer": letter,
        "pick": pick,
        "explanation": explanation,
        "mnemonic": mnemonic,
        "confidence": confidence,
    }


SYSTEM_PROMPT = (
    "你是一位严谨的中国计算机基础与湖北省技能高考命题研究专家。"
    "你会独立、仔细地解答单项选择题，并给出准确、简明的中文解析和记忆口诀。"
    "你只输出一个合法 JSON 对象，不输出 Markdown 代码块或多余文字。"
)


def build_messages(stem: str, options: list[str]) -> list[dict[str, str]]:
    opts = "\n".join(str(o).strip() for o in options)
    user = (
        "请解答下面这道单项选择题。题干和选项来自练习软件，可能有随机空格，请忽略排版差异。\n\n"
        f"【题干】\n{stem.strip()}\n\n【选项】\n{opts}\n\n"
        "要求：\n"
        "1. 逐项辨析，选出唯一正确答案；答案必须是选项字母（A/B/C/D 之一）。\n"
        "2. explanation 用一到三句话说明为什么选它（可点出错误项的问题）。\n"
        "3. mnemonic 给出一句不超过 30 字的记忆口诀。\n"
        "4. 只输出如下 JSON：{\"answer\":\"C\",\"explanation\":\"……\",\"mnemonic\":\"……\",\"confidence\":0.95}\n"
    )
    return [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}]


class AICache:
    """Durable AI answer cache backed by SQLite (``ai_cache`` table).

    v1.5.0+ merges cache entries into the question bank whenever they carry a
    stem + options; the ``ai_cache`` table only keeps records that cannot be
    attached to a question (legacy/malformed entries).  ``data`` remains a
    dict-like compatibility view of those rows.
    """

    def __init__(self, path: Path | None = None, *, db: Database | None = None):
        self.path = Path(path) if path else ai_cache_file()
        if db is not None:
            self.db = db
        else:
            target = self.path if self.path.suffix.lower() in (".db", ".sqlite", ".sqlite3") else self.path.with_name("ttlx.db")
            self.db = Database(target)
        self.db.connect()
        self._memory: dict[str, Any] = {}
        # Load a legacy JSON file into the table only when the database has
        # NOT already been migrated from JSON (migrate_legacy_json merges
        # cache entries into questions and keeps only un-attachable leftovers).
        # Re-importing after migration would duplicate every cached answer.
        try:
            migrated = self.db.get_meta("legacy_json_migrated")
        except Exception:
            migrated = None
        if not migrated and self.path.suffix.lower() == ".json" and self.path.is_file():
            self._import_legacy_file()

    def _import_legacy_file(self) -> None:
        try:
            obj = json.loads(self.path.read_text(encoding="utf-8-sig"))
        except Exception:
            return
        if not isinstance(obj, dict):
            return
        now = datetime.now().isoformat(timespec="seconds")
        with self.db.tx() as conn:
            for key, rec in obj.items():
                if not isinstance(rec, dict):
                    continue
                exists = conn.execute("SELECT 1 FROM ai_cache WHERE cache_key=?", (str(key),)).fetchone()
                if exists:
                    continue
                conn.execute(
                    "INSERT INTO ai_cache(cache_key, data_json, updated_at) VALUES (?,?,?)",
                    (str(key), json.dumps(rec, ensure_ascii=False), now),
                )

    @property
    def data(self) -> dict[str, Any]:
        with self.db.read() as conn:
            rows = conn.execute("SELECT cache_key, data_json FROM ai_cache ORDER BY rowid ASC").fetchall()
        out: dict[str, Any] = {}
        for r in rows:
            try:
                out[str(r["cache_key"])] = json.loads(r["data_json"])
            except Exception:
                continue
        return out

    @data.setter
    def data(self, value: dict[str, Any]) -> None:
        if not isinstance(value, dict):
            return
        self.replace_all(value)

    def replace_all(self, mapping: dict[str, Any]) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        with self.db.tx() as conn:
            conn.execute("DELETE FROM ai_cache")
            for key, rec in mapping.items():
                if not isinstance(rec, dict):
                    continue
                conn.execute(
                    "INSERT OR REPLACE INTO ai_cache(cache_key, data_json, updated_at) VALUES (?,?,?)",
                    (str(key), json.dumps(rec, ensure_ascii=False), now),
                )

    def get(self, key: str, options: list[str]) -> dict[str, Any] | None:
        with self.db.read() as conn:
            row = conn.execute("SELECT data_json FROM ai_cache WHERE cache_key=?", (str(key),)).fetchone()
        if not row:
            return None
        try:
            rec = json.loads(row["data_json"])
        except Exception:
            return None
        if not isinstance(rec, dict):
            return None
        target = norm(rec.get("pick"))
        if not target:
            return None
        for i, opt in enumerate(options):
            if norm(option_body(opt)) == target:
                out = dict(rec)
                out["answer"] = chr(65 + i)
                out["pick"] = option_body(options[i])
                out["cached"] = True
                return out
        return None

    def put(self, key: str, rec: dict[str, Any]) -> None:
        self._memory[str(key)] = rec
        self.save()

    def save(self) -> None:
        """Persist ``_memory`` entries into SQLite (row-level upsert)."""
        if not self._memory:
            return
        now = datetime.now().isoformat(timespec="seconds")
        with self.db.tx() as conn:
            for key, rec in self._memory.items():
                conn.execute(
                    "INSERT INTO ai_cache(cache_key, data_json, updated_at) VALUES (?,?,?) "
                    "ON CONFLICT(cache_key) DO UPDATE SET data_json=excluded.data_json, updated_at=excluded.updated_at",
                    (str(key), json.dumps(rec, ensure_ascii=False), now),
                )
        self._memory.clear()

    def close(self) -> None:
        self.db.close()


def solve_question(
    stem: str,
    options: list[str],
    settings: dict[str, Any],
    cache: AICache | None = None,
    *,
    use_cache: bool = True,
) -> dict[str, Any]:
    key = stem_key(stem)
    if cache and use_cache:
        hit = cache.get(key, options)
        if hit:
            hit["source"] = "ai-cache"
            return hit
    content, meta = chat_completion(build_messages(stem, options), settings)
    parsed = parse_answer(content, options)
    rec = {
        **parsed,
        "source": "ai",
        "model": meta.get("model") or settings.get("model"),
        "solved_at": datetime.now().isoformat(timespec="seconds"),
        "latency_ms": meta.get("latency_ms"),
        # Keep the original question with the answer so it can be restored to
        # the visible question bank even without a run artifact.
        "stem": str(stem).strip(),
        "options": [str(option).strip() for option in options],
    }
    if cache:
        cache.put(key, rec)
    return dict(rec)


def test_connection(settings: dict[str, Any]) -> dict[str, Any]:
    started = time.time()
    try:
        configured_retries = int(settings.get("max_retries") if settings.get("max_retries") is not None else 2)
    except (TypeError, ValueError):
        configured_retries = 2
    # The probe is deliberately short-lived, but a single TCP reset (WinError
    # 10054) is common on remote relays and says nothing about credentials.
    # Older UIs also hard-code max_retries=0, so keep at least two attempts.
    probe = {
        **settings,
        "timeout": min(float(settings.get("timeout") or 30), 30),
        "max_retries": max(2, configured_retries),
    }
    content, meta = chat_completion(
        [{"role": "user", "content": "请只回复两个字符：OK"}], probe, max_tokens=TEST_MAX_TOKENS
    )
    return {
        "ok": True,
        "reply": content.strip()[:80],
        "model": meta.get("model"),
        "latency_ms": int((time.time() - started) * 1000),
    }
