"""OpenAI-compatible AI solver (DeepSeek / OpenAI / Ollama / vLLM ...)."""

from __future__ import annotations

import http.client
import json
import math
import re
import socket
import time
import urllib.error
import urllib.request
import uuid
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


def models_url_for(base_url: str) -> str:
    base = str(base_url or "").strip().rstrip("/")
    if not base:
        raise AIError("未配置 AI 接口地址", fatal=True)
    if base.endswith("/chat/completions"):
        base = base[: -len("/chat/completions")]
    if base.endswith("/models"):
        return base
    if base.endswith("/v1"):
        return base + "/models"
    return base + "/v1/models"


# ---------------------------------------------------------------------------
# v1.6.0: live event sink + durable call logger.  ``Agent`` configures these
# once at start-up.  When nothing is configured (unit tests, CLI use) the
# helpers are cheap no-ops.
# ---------------------------------------------------------------------------
_EVENT_SINK: Any = None
_CALL_LOGGER: Any = None
_CALL_CONTEXT: dict[str, Any] = {}


def configure_ai(sink: Any = None, logger: Any = None) -> None:
    """Install the event sink (``sink(event, payload)``) and call logger."""
    global _EVENT_SINK, _CALL_LOGGER
    _EVENT_SINK = sink
    _CALL_LOGGER = logger


class call_context:
    """Annotate the next AI call with purpose/preview without changing the
    public ``chat_completion`` signature (tests monkeypatch it with strict
    keyword signatures)."""

    def __init__(self, **kwargs: Any):
        self.kwargs = kwargs
        self.previous: dict[str, Any] = {}

    def __enter__(self) -> "call_context":
        self.previous = dict(_CALL_CONTEXT)
        _CALL_CONTEXT.update(self.kwargs)
        return self

    def __exit__(self, *_exc: Any) -> None:
        _CALL_CONTEXT.clear()
        _CALL_CONTEXT.update(self.previous)


def _emit(event: str, payload: dict[str, Any]) -> None:
    sink = _EVENT_SINK
    if sink is None:
        return
    try:
        sink(event, payload)
    except Exception:
        pass


def estimate_tokens(text: str) -> int:
    """Rough fallback when a provider omits ``usage`` (ASCII ~4 chars/token,
    CJK ~1 char/token).  Always flagged as estimated in the UI."""
    if not text:
        return 0
    ascii_chars = sum(1 for ch in text if ord(ch) < 128)
    other = len(text) - ascii_chars
    return max(1, int(math.ceil(ascii_chars / 4.0 + other)))


def _normalise_usage(raw: Any) -> dict[str, int] | None:
    if not isinstance(raw, dict):
        return None
    prompt = raw.get("prompt_tokens", raw.get("input_tokens"))
    completion = raw.get("completion_tokens", raw.get("output_tokens"))
    total = raw.get("total_tokens")
    reasoning = raw.get("reasoning_tokens")
    details = raw.get("completion_tokens_details")
    if not reasoning and isinstance(details, dict):
        reasoning = details.get("reasoning_tokens")
    if prompt is None and completion is None and total is None:
        return None
    try:
        prompt_i = int(prompt or 0)
        completion_i = int(completion or 0)
        total_i = int(total if total is not None else prompt_i + completion_i)
        reasoning_i = int(reasoning or 0)
    except (TypeError, ValueError):
        return None
    return {
        "prompt_tokens": max(0, prompt_i),
        "completion_tokens": max(0, completion_i),
        "reasoning_tokens": max(0, reasoning_i),
        "total_tokens": max(0, total_i),
    }


def _cost_for(usage: dict[str, int], settings: dict[str, Any]) -> float:
    try:
        price_in = float(settings.get("price_in") or 0.0)
        price_out = float(settings.get("price_out") or 0.0)
    except (TypeError, ValueError):
        return 0.0
    if not price_in and not price_out:
        return 0.0
    cost = usage.get("prompt_tokens", 0) / 1_000_000.0 * price_in
    cost += usage.get("completion_tokens", 0) / 1_000_000.0 * price_out
    return round(cost, 6)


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


def _headers(settings: dict[str, Any]) -> dict[str, str]:
    headers = {
        "Content-Type": "application/json",
        "Accept": "text/event-stream, application/json",
        "User-Agent": "TTLX-Studio/1.6",
    }
    key = str(settings.get("api_key") or "").strip()
    if key:
        headers["Authorization"] = f"Bearer {key}"
    return headers


def _http_error(exc: urllib.error.HTTPError, retries_left: bool) -> AIError:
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
    return AIError(f"{hint}（HTTP {status}）：{msg}", fatal=fatal, status=status)


class _StreamUnsupported(RuntimeError):
    pass


def _message_text(message: Any) -> str:
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, list):
        return "".join(str(p.get("text") or "") for p in content if isinstance(p, dict))
    return str(content or "")


def _parse_completion(obj: Any) -> tuple[str, str, str | None, dict[str, int] | None, str]:
    """Parse a non-streaming chat completion object."""
    if not isinstance(obj, dict):
        raise AIError("AI 返回结构异常（不是 JSON 对象）", fatal=False)
    if obj.get("error") and not obj.get("choices"):
        err = obj.get("error")
        msg = err.get("message") if isinstance(err, dict) else str(err)
        raise AIError(f"AI 接口错误：{msg}", fatal=False)
    try:
        choice = obj["choices"][0]
        message = choice["message"]
    except Exception:
        raise AIError("AI 返回结构异常（缺少 choices[0].message.content）", fatal=False)
    content = _message_text(message)
    reasoning = str(message.get("reasoning_content") or message.get("reasoning") or "")
    usage = _normalise_usage(obj.get("usage"))
    return content, reasoning, choice.get("finish_reason"), usage, str(obj.get("model") or "")


def _chat_completion_nonstream(
    url: str,
    model: str,
    messages: list[dict[str, str]],
    settings: dict[str, Any],
    max_tokens: int,
) -> tuple[str, dict[str, Any]]:
    timeout = float(settings.get("timeout") or 60)
    retries = max(0, int(settings.get("max_retries") if settings.get("max_retries") is not None else 2))
    payload: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": float(settings.get("temperature") if settings.get("temperature") is not None else 0.1),
        "stream": False,
        "max_tokens": max(1, int(max_tokens)),
    }
    headers = _headers(settings)
    headers["Accept"] = "application/json"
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
            content, reasoning, finish_reason, usage, resp_model = _parse_completion(obj)
            has_reasoning = bool(reasoning)
            budget = int(payload["max_tokens"])
            text = str(content or "")
            truncated = finish_reason == "length"
            # A reasoning model can return partial final text when the budget
            # runs out (the thinking alone may have used most of it).  Retry
            # with a larger budget in both cases.
            can_grow = attempt < retries and budget < MAX_REASONING_RETRY_TOKENS
            if truncated and can_grow:
                next_budget = min(MAX_REASONING_RETRY_TOKENS, budget * 2)
                if next_budget > budget:
                    payload["max_tokens"] = next_budget
                    last_err = AIError(
                        f"AI 输出达到上限（max_tokens={budget}），正在提高输出上限重试",
                        fatal=False,
                    )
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
                    "model": resp_model or model,
                    "usage": usage or {},
                    "finish_reason": finish_reason,
                    "latency_ms": int((time.time() - started) * 1000),
                    "max_tokens": budget,
                    "reasoning": reasoning,
                    "stream": False,
                    "first_token_ms": None,
                }
                if truncated:
                    meta["truncated"] = True
                return text, meta
        except urllib.error.HTTPError as exc:
            last_err = _http_error(exc, attempt < retries)
            if last_err.fatal or attempt >= retries:
                raise last_err
        except urllib.error.URLError as exc:
            last_err = AIError(f"无法连接 AI 接口 {url}：{exc.reason}", fatal=False)
            if attempt >= retries:
                last_err.fatal = True
                raise last_err
        except (socket.timeout, TimeoutError) as exc:
            last_err = AIError(f"AI 请求超时（{timeout:.0f}s）：{exc}", fatal=False)
            if attempt >= retries:
                last_err.fatal = True
                raise last_err
        except (ConnectionError, http.client.HTTPException) as exc:
            last_err = AIError(f"无法连接 AI 接口 {url}：{exc}", fatal=False)
            if attempt >= retries:
                last_err.fatal = True
                raise last_err
        if attempt < retries:
            time.sleep(min(4.0, 0.8 * (2 ** attempt)))
    raise last_err or AIError("AI 调用失败", fatal=True)


def _chat_completion_stream(
    url: str,
    model: str,
    messages: list[dict[str, str]],
    settings: dict[str, Any],
    max_tokens: int,
    *,
    call_id: str,
    started: float,
) -> tuple[str, dict[str, Any]]:
    timeout = float(settings.get("timeout") or 60)
    retries = max(0, int(settings.get("max_retries") if settings.get("max_retries") is not None else 2))
    budget = max(1, int(max_tokens))
    attempt = 0
    stream_options_ok = True
    last_err: AIError | None = None
    while attempt <= retries:
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": float(settings.get("temperature") if settings.get("temperature") is not None else 0.1),
            "stream": True,
            "max_tokens": budget,
        }
        if stream_options_ok:
            payload["stream_options"] = {"include_usage": True}
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(url, data=data, headers=_headers(settings), method="POST")
        try:
            resp = urllib.request.urlopen(req, timeout=timeout)
        except urllib.error.HTTPError as exc:
            err = _http_error(exc, attempt < retries)
            if exc.code in (400, 422):
                if stream_options_ok:
                    stream_options_ok = False
                    continue
                raise _StreamUnsupported(str(err))
            last_err = err
            if err.fatal or attempt >= retries:
                raise err
            attempt += 1
            time.sleep(min(4.0, 0.8 * (2 ** (attempt - 1))))
            continue
        except urllib.error.URLError as exc:
            last_err = AIError(f"无法连接 AI 接口 {url}：{exc.reason}", fatal=False)
            if attempt >= retries:
                last_err.fatal = True
                raise last_err
            attempt += 1
            time.sleep(min(4.0, 0.8 * (2 ** (attempt - 1))))
            continue
        except (socket.timeout, TimeoutError) as exc:
            last_err = AIError(f"AI 请求超时（{timeout:.0f}s）：{exc}", fatal=False)
            if attempt >= retries:
                last_err.fatal = True
                raise last_err
            attempt += 1
            time.sleep(min(4.0, 0.8 * (2 ** (attempt - 1))))
            continue
        except (ConnectionError, http.client.HTTPException) as exc:
            last_err = AIError(f"无法连接 AI 接口 {url}：{exc}", fatal=False)
            if attempt >= retries:
                last_err.fatal = True
                raise last_err
            attempt += 1
            time.sleep(min(4.0, 0.8 * (2 ** (attempt - 1))))
            continue

        # ---- read the response (SSE or a proxy that ignored stream=True) ----
        reasoning_parts: list[str] = []
        content_parts: list[str] = []
        pending_reason: list[str] = []
        pending_content: list[str] = []
        usage_raw: Any = None
        finish_reason: str | None = None
        resp_model = ""
        first_token_ms: int | None = None
        last_flush = time.time()
        stream_failed: AIError | None = None

        def note_first() -> None:
            nonlocal first_token_ms
            if first_token_ms is None:
                first_token_ms = int((time.time() - started) * 1000)

        def flush(force: bool = False) -> None:
            nonlocal last_flush
            now = time.time()
            if pending_reason and (force or now - last_flush >= 0.06 or sum(len(x) for x in pending_reason) >= 120):
                _emit("ai_reasoning_delta", {"call_id": call_id, "text": "".join(pending_reason)})
                pending_reason.clear()
                last_flush = now
            if pending_content and (force or now - last_flush >= 0.06 or sum(len(x) for x in pending_content) >= 120):
                _emit("ai_content_delta", {"call_id": call_id, "text": "".join(pending_content)})
                pending_content.clear()
                last_flush = now

        try:
            with resp:
                ctype = (resp.headers.get("Content-Type") or "").lower()
                if "application/json" in ctype:
                    raw = resp.read()
                    try:
                        obj = json.loads(raw.decode("utf-8"))
                    except Exception as exc:
                        raise AIError(f"AI 返回的不是合法 JSON: {exc}", fatal=False)
                    text, reasoning, finish_reason, usage, resp_model = _parse_completion(obj)
                    if reasoning:
                        note_first()
                        _emit("ai_reasoning_delta", {"call_id": call_id, "text": reasoning})
                    if text:
                        note_first()
                        _emit("ai_content_delta", {"call_id": call_id, "text": text})
                    content_parts = [text]
                    reasoning_parts = [reasoning]
                    usage_raw = usage
                else:
                    for raw_line in resp:
                        line = raw_line.decode("utf-8", errors="replace").strip()
                        if not line or line.startswith(":"):
                            continue
                        if not line.startswith("data:"):
                            continue
                        payload_text = line[5:].strip()
                        if not payload_text:
                            continue
                        if payload_text == "[DONE]":
                            break
                        try:
                            chunk = json.loads(payload_text)
                        except Exception:
                            continue
                        if not isinstance(chunk, dict):
                            continue
                        if chunk.get("error"):
                            err = chunk["error"]
                            msg = err.get("message") if isinstance(err, dict) else str(err)
                            raise AIError(f"AI 流式响应错误：{msg}", fatal=False)
                        if chunk.get("model"):
                            resp_model = str(chunk["model"])
                        if chunk.get("usage"):
                            usage_raw = chunk["usage"]
                        for choice in chunk.get("choices") or []:
                            if not isinstance(choice, dict):
                                continue
                            delta = choice.get("delta") or choice.get("message") or {}
                            if not isinstance(delta, dict):
                                continue
                            r = delta.get("reasoning_content") or delta.get("reasoning")
                            c = delta.get("content")
                            if isinstance(c, list):
                                c = "".join(str(p.get("text") or "") for p in c if isinstance(p, dict))
                            if r:
                                note_first()
                                text_r = str(r)
                                reasoning_parts.append(text_r)
                                pending_reason.append(text_r)
                            if c:
                                note_first()
                                text_c = str(c)
                                content_parts.append(text_c)
                                pending_content.append(text_c)
                            if choice.get("finish_reason"):
                                finish_reason = str(choice["finish_reason"])
                        flush(False)
                    flush(True)
        except AIError as exc:
            stream_failed = exc
        except (socket.timeout, TimeoutError) as exc:
            stream_failed = AIError(f"AI 请求超时（{timeout:.0f}s）：{exc}", fatal=False)
        except (ConnectionError, http.client.HTTPException, OSError) as exc:
            stream_failed = AIError(f"AI 流式响应中断：{exc}", fatal=False)

        if stream_failed is not None:
            last_err = stream_failed
            if attempt >= retries:
                last_err.fatal = True
                raise last_err
            _emit("ai_call_reset", {"call_id": call_id})
            attempt += 1
            time.sleep(min(4.0, 0.8 * (2 ** (attempt - 1))))
            continue

        text = "".join(content_parts)
        reasoning = "".join(reasoning_parts)
        truncated = finish_reason == "length"
        can_grow = attempt < retries and budget < MAX_REASONING_RETRY_TOKENS
        if truncated and can_grow:
            next_budget = min(MAX_REASONING_RETRY_TOKENS, budget * 2)
            if next_budget > budget:
                budget = next_budget
                _emit("ai_call_reset", {"call_id": call_id})
                attempt += 1
                time.sleep(min(4.0, 0.8 * (2 ** (attempt - 1))))
                continue
        if not text.strip():
            if truncated:
                why = "推理模型把输出额度用于思考，尚未生成最终回答" if reasoning else "模型输出达到上限，没有生成最终回答"
                raise AIError(
                    f"{why}（finish_reason=length，max_tokens={budget}）；请提高输出上限或改用非推理模型",
                    fatal=False,
                )
            why = "（推理模型只返回了思考内容，没有最终回答）" if reasoning else ""
            raise AIError(f"AI 返回了空内容{why}", fatal=False)
        usage = _normalise_usage(usage_raw)
        meta = {
            "model": resp_model or model,
            "usage": usage or {},
            "finish_reason": finish_reason,
            "latency_ms": int((time.time() - started) * 1000),
            "first_token_ms": first_token_ms,
            "max_tokens": budget,
            "reasoning": reasoning,
            "stream": True,
            "_deltas_emitted": True,
        }
        if truncated:
            meta["truncated"] = True
        return text, meta
    raise last_err or AIError("AI 调用失败", fatal=True)


def _log_call(record: dict[str, Any]) -> None:
    logger = _CALL_LOGGER
    if logger is None:
        return
    try:
        logger.finish(record)
    except Exception:
        pass


def chat_completion(messages: list[dict[str, str]], settings: dict[str, Any], *, max_tokens: int = 900) -> tuple[str, dict[str, Any]]:
    """Call ``/chat/completions`` with retries; returns ``(content, meta)``.

    When ``settings["stream"]`` is true the response is consumed as SSE and
    reasoning/content deltas are emitted live.  Every call emits start/usage/
    end events and (when a logger is configured) is persisted to SQLite.
    """
    url = endpoint_for(settings.get("base_url", ""))
    model = str(settings.get("model") or "").strip()
    if not model:
        raise AIError("未配置模型名称", fatal=True)
    context = dict(_CALL_CONTEXT)
    purpose = str(context.get("purpose") or "chat")
    preview = str(context.get("preview") or "")[:300]
    site_id = str(settings.get("site_id") or "")
    site_name = str(settings.get("site_name") or "")
    call_id = "ai-" + uuid.uuid4().hex[:12]
    started_at = datetime.now().isoformat(timespec="seconds")
    started = time.time()
    stream = bool(settings.get("stream", False))
    _emit(
        "ai_call_start",
        {
            "call_id": call_id,
            "purpose": purpose,
            "site_id": site_id,
            "site_name": site_name,
            "model": model,
            "started_at": started_at,
            "stream": stream,
            "preview": preview,
        },
    )
    try:
        if stream:
            try:
                content, meta = _chat_completion_stream(
                    url, model, messages, settings, max_tokens, call_id=call_id, started=started
                )
            except _StreamUnsupported:
                content, meta = _chat_completion_nonstream(url, model, messages, settings, max_tokens)
                meta["stream"] = False
        else:
            content, meta = _chat_completion_nonstream(url, model, messages, settings, max_tokens)
    except AIError as exc:
        latency_ms = int((time.time() - started) * 1000)
        finished_at = datetime.now().isoformat(timespec="seconds")
        _emit(
            "ai_call_end",
            {
                "call_id": call_id,
                "status": "error",
                "error": str(exc),
                "latency_ms": latency_ms,
                "model": model,
                "site_name": site_name,
                "purpose": purpose,
                "started_at": started_at,
                "finished_at": finished_at,
            },
        )
        _log_call(
            {
                "call_id": call_id,
                "started_at": started_at,
                "finished_at": finished_at,
                "site_id": site_id,
                "site_name": site_name,
                "model": model,
                "purpose": purpose,
                "status": "error",
                "error": str(exc)[:1000],
                "latency_ms": latency_ms,
                "first_token_ms": None,
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "reasoning_tokens": 0,
                "total_tokens": 0,
                "cost": 0.0,
                "usage_estimated": False,
                "reasoning_text": "",
                "content_text": "",
                "request_preview": preview,
            }
        )
        raise

    reasoning = str(meta.get("reasoning") or "")
    content = str(content or "")
    usage = _normalise_usage(meta.get("usage"))
    estimated = False
    if usage is None or (usage["prompt_tokens"] == 0 and usage["completion_tokens"] == 0 and usage["total_tokens"] == 0):
        prompt_text = "\n".join(str(m.get("content") or "") for m in messages if isinstance(m, dict))
        prompt_est = estimate_tokens(prompt_text)
        comp_est = estimate_tokens(reasoning + content)
        usage = {
            "prompt_tokens": prompt_est,
            "completion_tokens": comp_est,
            "reasoning_tokens": estimate_tokens(reasoning),
            "total_tokens": prompt_est + comp_est,
        }
        estimated = True
    cost = _cost_for(usage, settings)
    latency_ms = int(meta.get("latency_ms") or int((time.time() - started) * 1000))
    first_token_ms = meta.get("first_token_ms")
    finish_reason = meta.get("finish_reason")
    finished_at = datetime.now().isoformat(timespec="seconds")
    meta.update(
        {
            "usage": usage,
            "prompt_tokens": usage["prompt_tokens"],
            "completion_tokens": usage["completion_tokens"],
            "reasoning_tokens": usage["reasoning_tokens"],
            "total_tokens": usage["total_tokens"],
            "usage_estimated": estimated,
            "cost": cost,
            "latency_ms": latency_ms,
            "first_token_ms": first_token_ms,
            "call_id": call_id,
            "purpose": purpose,
            "site_name": site_name,
            "reasoning": reasoning,
        }
    )
    if not meta.get("_deltas_emitted"):
        if reasoning:
            _emit("ai_reasoning_delta", {"call_id": call_id, "text": reasoning})
        if content:
            _emit("ai_content_delta", {"call_id": call_id, "text": content})
    _emit(
        "ai_usage",
        {
            "call_id": call_id,
            "prompt_tokens": usage["prompt_tokens"],
            "completion_tokens": usage["completion_tokens"],
            "reasoning_tokens": usage["reasoning_tokens"],
            "total_tokens": usage["total_tokens"],
            "cost": cost,
            "usage_estimated": estimated,
        },
    )
    _emit(
        "ai_call_end",
        {
            "call_id": call_id,
            "status": "ok",
            "error": "",
            "latency_ms": latency_ms,
            "first_token_ms": first_token_ms,
            "prompt_tokens": usage["prompt_tokens"],
            "completion_tokens": usage["completion_tokens"],
            "reasoning_tokens": usage["reasoning_tokens"],
            "total_tokens": usage["total_tokens"],
            "cost": cost,
            "usage_estimated": estimated,
            "finish_reason": finish_reason,
            "model": meta.get("model") or model,
            "site_name": site_name,
            "purpose": purpose,
            "started_at": started_at,
            "finished_at": finished_at,
        },
    )
    _log_call(
        {
            "call_id": call_id,
            "started_at": started_at,
            "finished_at": finished_at,
            "site_id": site_id,
            "site_name": site_name,
            "model": str(meta.get("model") or model),
            "purpose": purpose,
            "status": "ok",
            "error": "",
            "latency_ms": latency_ms,
            "first_token_ms": first_token_ms,
            "prompt_tokens": usage["prompt_tokens"],
            "completion_tokens": usage["completion_tokens"],
            "reasoning_tokens": usage["reasoning_tokens"],
            "total_tokens": usage["total_tokens"],
            "cost": cost,
            "usage_estimated": estimated,
            "reasoning_text": reasoning[:400_000],
            "content_text": content[:400_000],
            "request_preview": preview,
        }
    )
    return content, meta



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
    with call_context(purpose="choice", preview=stem[:200]):
        content, meta = chat_completion(build_messages(stem, options), settings)
    parsed = parse_answer(content, options)
    rec = {
        **parsed,
        "source": "ai",
        "model": meta.get("model") or settings.get("model"),
        "solved_at": datetime.now().isoformat(timespec="seconds"),
        "latency_ms": meta.get("latency_ms"),
        "tokens": meta.get("total_tokens"),
        "prompt_tokens": meta.get("prompt_tokens"),
        "completion_tokens": meta.get("completion_tokens"),
        "cost": meta.get("cost"),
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
    with call_context(purpose="test", preview="连接测试：请只回复 OK"):
        content, meta = chat_completion(
            [{"role": "user", "content": "请只回复两个字符：OK"}], probe, max_tokens=TEST_MAX_TOKENS
        )
    return {
        "ok": True,
        "reply": content.strip()[:80],
        "model": meta.get("model"),
        "latency_ms": meta.get("latency_ms") or int((time.time() - started) * 1000),
        "first_token_ms": meta.get("first_token_ms"),
        "finish_reason": meta.get("finish_reason"),
        "prompt_tokens": meta.get("prompt_tokens", 0),
        "completion_tokens": meta.get("completion_tokens", 0),
        "reasoning_tokens": meta.get("reasoning_tokens", 0),
        "total_tokens": meta.get("total_tokens", 0),
        "usage": meta.get("usage") or {},
        "usage_estimated": bool(meta.get("usage_estimated")),
        "cost": meta.get("cost", 0.0),
        "reasoning": meta.get("reasoning") or "",
        "stream": bool(meta.get("stream")),
    }


def list_models(settings: dict[str, Any]) -> dict[str, Any]:
    """Fetch the model list from an OpenAI-compatible ``/models`` endpoint.

    Falls back to Ollama's native ``/api/tags`` when ``/models`` is missing.
    """
    base = str(settings.get("base_url") or "").strip()
    url = models_url_for(base)
    timeout = min(float(settings.get("timeout") or 30), 30)
    headers = {"Accept": "application/json", "User-Agent": "TTLX-Studio/1.6"}
    key = str(settings.get("api_key") or "").strip()
    if key:
        headers["Authorization"] = f"Bearer {key}"
    started = time.time()
    candidates = [url]
    root = base.rstrip("/")
    if root.endswith("/chat/completions"):
        root = root[: -len("/chat/completions")]
    if root.endswith("/v1"):
        root = root[:-3]
    if root:
        candidates.append(root + "/api/tags")
    last_err: AIError | None = None
    for idx, target in enumerate(candidates):
        req = urllib.request.Request(target, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
            try:
                obj = json.loads(raw.decode("utf-8"))
            except Exception as exc:
                raise AIError(f"模型列表返回的不是合法 JSON: {exc}", fatal=False)
            models: list[str] = []
            if isinstance(obj, dict):
                items = obj.get("data")
                if not isinstance(items, list):
                    items = obj.get("models")
                if isinstance(items, list):
                    for item in items:
                        if isinstance(item, dict):
                            mid = item.get("id") or item.get("name") or item.get("model")
                            if mid:
                                models.append(str(mid))
                        elif isinstance(item, str):
                            models.append(item)
            seen: set[str] = set()
            unique: list[str] = []
            for mid in models:
                if mid not in seen:
                    seen.add(mid)
                    unique.append(mid)
            unique.sort(key=str.lower)
            return {
                "ok": True,
                "models": unique,
                "count": len(unique),
                "endpoint": target,
                "latency_ms": int((time.time() - started) * 1000),
            }
        except urllib.error.HTTPError as exc:
            last_err = _http_error(exc, False)
            if exc.code in (401, 403):
                raise last_err
            if idx + 1 >= len(candidates):
                raise last_err
        except urllib.error.URLError as exc:
            last_err = AIError(f"无法连接 AI 接口 {target}：{exc.reason}", fatal=False)
            if idx + 1 >= len(candidates):
                raise last_err
        except (socket.timeout, TimeoutError) as exc:
            last_err = AIError(f"获取模型列表超时（{timeout:.0f}s）：{exc}", fatal=False)
            if idx + 1 >= len(candidates):
                raise last_err
    raise last_err or AIError("获取模型列表失败", fatal=True)
