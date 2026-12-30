"""v1.6.0: streaming reasoning/token telemetry, multi-site AI config and
model-list fetching."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from ttlx_agent import ai as ai_module
from ttlx_agent.ai import AIError, list_models
from ttlx_agent.ai_log import AICallLogger
from ttlx_agent.config import Config
from ttlx_agent.storage import Database


class _SSEServer:
    """Tiny OpenAI-compatible server supporting SSE streaming + /models."""

    def __init__(self, *, reasoning="", content="", usage=None, models=None, reject_stream_options=False):
        self.reasoning = reasoning
        self.content = content
        self.usage = usage
        self.models = models or []
        self.reject_stream_options = reject_stream_options
        self.requests = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                outer.requests.append({"method": "GET", "path": self.path})
                if self.path.rstrip("/").endswith("/models"):
                    data = json.dumps({"object": "list", "data": [{"id": m} for m in outer.models]}).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                else:
                    self.send_response(404)
                    self.end_headers()

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                outer.requests.append({"method": "POST", "path": self.path, "headers": dict(self.headers), "body": body})
                if outer.reject_stream_options and "stream_options" in body:
                    err = json.dumps({"error": {"message": "stream_options not supported"}}).encode("utf-8")
                    self.send_response(400)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(err)))
                    self.end_headers()
                    self.wfile.write(err)
                    return
                if not body.get("stream"):
                    payload = {
                        "model": body.get("model"),
                        "choices": [{"message": {"content": outer.content, "reasoning_content": outer.reasoning}, "finish_reason": "stop"}],
                        "usage": outer.usage or {},
                    }
                    raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                    return
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                chunks = []
                if outer.reasoning:
                    half = max(1, len(outer.reasoning) // 2)
                    chunks.append({"choices": [{"delta": {"reasoning_content": outer.reasoning[:half]}}]})
                    chunks.append({"choices": [{"delta": {"reasoning_content": outer.reasoning[half:]}}]})
                if outer.content:
                    half = max(1, len(outer.content) // 2)
                    chunks.append({"choices": [{"delta": {"content": outer.content[:half]}}]})
                    chunks.append({"choices": [{"delta": {"content": outer.content[half:]}}]})
                chunks.append({"choices": [{"delta": {}, "finish_reason": "stop"}]})
                if outer.usage:
                    chunks.append({"choices": [], "usage": outer.usage})
                for chunk in chunks:
                    self.wfile.write(("data: " + json.dumps(chunk, ensure_ascii=False) + "\n\n").encode("utf-8"))
                self.wfile.write(b"data: [DONE]\n\n")
                self.wfile.flush()

            def log_message(self, *args):
                pass

        self.httpd = HTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    @property
    def base_url(self):
        return f"http://127.0.0.1:{self.port}/v1"

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def test_multisite_config_migration_and_key_masking(tmp_path):
    cfg = Config(tmp_path / "config.json")
    ai = cfg.ai_public()
    assert len(ai["sites"]) == 1
    site = ai["sites"][0]
    assert site["id"] == "default" and site["base_url"].startswith("https://api.deepseek.com")
    # legacy flat update still drives the active site
    cfg.update({"ai": {"api_key": "sk-legacy-secret-123456", "model": "deepseek-reasoner"}})
    assert cfg.ai["api_key"] == "sk-legacy-secret-123456"
    assert cfg.ai["model"] == "deepseek-reasoner"
    pub = cfg.public()
    assert "sk-legacy-secret" not in json.dumps(pub)
    assert pub["ai"]["api_key_set"] is True and pub["ai"]["sites"][0]["keys"][0]["api_key_set"] is True
    # add a second site with two keys and two models
    cfg.ai_site_save({"id": "site-b", "name": "备用站点", "base_url": "https://relay.example/v1", "provider": "custom"})
    cfg.ai_key_add("site-b", "主 Key", "sk-second-secret-abcdef")
    cfg.ai_key_add("site-b", "备用 Key", "sk-third-secret-abcdef")
    cfg.ai_model_add("site-b", "gpt-4o-mini", price_in=1.5, price_out=6.0)
    cfg.ai_model_add("site-b", "gpt-4o", price_in=15.0, price_out=60.0)
    cfg.ai_site_activate("site-b")
    assert cfg.ai["model"] == "gpt-4o-mini" and cfg.ai["price_in"] == 1.5
    settings = cfg.ai_settings_for("site-b")
    assert settings["site_id"] == "site-b" and settings["api_key"] == "sk-second-secret-abcdef"
    cfg.ai_model_activate("site-b", "gpt-4o")
    cfg.ai_key_activate("site-b", cfg.ai_site("site-b")["keys"][1]["id"])
    settings = cfg.ai_settings_for("site-b")
    assert settings["model"] == "gpt-4o" and settings["api_key"] == "sk-third-secret-abcdef"
    # keys are never exposed in public output
    pub_text = json.dumps(cfg.public(), ensure_ascii=False)
    for secret in ("sk-legacy-secret-123456", "sk-second-secret-abcdef", "sk-third-secret-abcdef"):
        assert secret not in pub_text
    # deleting keys/models/sites updates defaults
    cfg.ai_model_delete("site-b", "gpt-4o")
    assert cfg.ai["model"] == "gpt-4o-mini"
    cfg.ai_site_activate("default")
    assert cfg.ai["base_url"].startswith("https://api.deepseek.com")
    cfg.ai_site_delete("site-b")
    assert len(cfg.ai_site_list()) == 1
    with pytest.raises(ValueError):
        cfg.ai_site_delete("default")


def test_sse_streaming_emits_reasoning_usage_and_logs(tmp_path, monkeypatch):
    monkeypatch.setenv("TTLX_DATA_DIR", str(tmp_path))
    db = Database(tmp_path / "ttlx.db")
    logger = AICallLogger(db)
    events = []
    ai_module.configure_ai(sink=lambda e, p: events.append((e, p)), logger=logger)
    srv = _SSEServer(
        reasoning="先看题干，再排除错误项。",
        content='{"answer":"B","explanation":"乙正确"}',
        usage={"prompt_tokens": 120, "completion_tokens": 80, "total_tokens": 200, "completion_tokens_details": {"reasoning_tokens": 50}},
    )
    try:
        settings = {
            "base_url": srv.base_url, "model": "mock-reasoner", "api_key": "sk-test",
            "timeout": 10, "max_retries": 0, "stream": True, "site_id": "default", "site_name": "默认站点",
            "price_in": 2.0, "price_out": 8.0,
        }
        with ai_module.call_context(purpose="choice", preview="测试题干"):
            content, meta = ai_module.chat_completion([{"role": "user", "content": "hi"}], settings, max_tokens=64)
    finally:
        srv.close()
        ai_module.configure_ai(None, None)
    assert content == '{"answer":"B","explanation":"乙正确"}'
    assert meta["reasoning"] == "先看题干，再排除错误项。"
    assert meta["stream"] is True
    assert meta["prompt_tokens"] == 120 and meta["completion_tokens"] == 80 and meta["reasoning_tokens"] == 50
    assert meta["total_tokens"] == 200
    assert meta["cost"] == pytest.approx(120 / 1e6 * 2.0 + 80 / 1e6 * 8.0)
    assert meta["usage_estimated"] is False
    # stream request asked for usage
    post = next(r for r in srv.requests if r["method"] == "POST")
    assert post["body"]["stream"] is True and post["body"]["stream_options"] == {"include_usage": True}
    names = [e for e, _ in events]
    assert names[0] == "ai_call_start" and names[-1] == "ai_call_end"
    assert "ai_reasoning_delta" in names and "ai_content_delta" in names and "ai_usage" in names
    reasoning_text = "".join(p["text"] for e, p in events if e == "ai_reasoning_delta")
    content_text = "".join(p["text"] for e, p in events if e == "ai_content_delta")
    assert reasoning_text == "先看题干，再排除错误项。"
    assert content_text == '{"answer":"B","explanation":"乙正确"}'
    # persisted to SQLite
    listed = logger.list()
    assert listed["total"] == 1
    item = listed["items"][0]
    assert item["purpose"] == "choice" and item["status"] == "ok" and item["model"] == "mock-reasoner"
    assert item["total_tokens"] == 200 and item["reasoning_chars"] == len("先看题干，再排除错误项。")
    detail = logger.detail(item["call_id"])
    assert detail["reasoning_text"] == "先看题干，再排除错误项。"
    assert detail["content_text"].startswith('{"answer"')
    assert detail["request_preview"] == "测试题干"
    stats = logger.stats()
    assert stats["calls"] == 1 and stats["total_tokens"] == 200 and stats["reasoning_tokens"] == 50
    assert stats["cost"] == pytest.approx(meta["cost"])


def test_stream_falls_back_when_stream_options_rejected(tmp_path, monkeypatch):
    monkeypatch.setenv("TTLX_DATA_DIR", str(tmp_path))
    srv = _SSEServer(reasoning="think", content="OK", usage={"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7}, reject_stream_options=True)
    try:
        settings = {"base_url": srv.base_url, "model": "m", "api_key": "", "timeout": 10, "max_retries": 0, "stream": True}
        content, meta = ai_module.chat_completion([{"role": "user", "content": "hi"}], settings)
    finally:
        srv.close()
    assert content == "OK" and meta["stream"] is True and meta["total_tokens"] == 7
    posts = [r for r in srv.requests if r["method"] == "POST"]
    assert len(posts) == 2 and "stream_options" in posts[0]["body"] and "stream_options" not in posts[1]["body"]


def test_stream_falls_back_to_nonstream_for_json_response(tmp_path, monkeypatch):
    monkeypatch.setenv("TTLX_DATA_DIR", str(tmp_path))
    srv = _SSEServer(reasoning="hidden", content="OK", usage={"prompt_tokens": 4, "completion_tokens": 1, "total_tokens": 5})
    try:
        settings = {"base_url": srv.base_url, "model": "m", "api_key": "", "timeout": 10, "max_retries": 0, "stream": False}
        content, meta = ai_module.chat_completion([{"role": "user", "content": "hi"}], settings)
    finally:
        srv.close()
    assert content == "OK" and meta["stream"] is False and meta["reasoning"] == "hidden"
    assert meta["total_tokens"] == 5


def test_list_models_and_fallback(tmp_path, monkeypatch):
    srv = _SSEServer(models=["z-model", "a-model", "a-model"])
    try:
        settings = {"base_url": srv.base_url, "api_key": "sk-test", "timeout": 5}
        result = list_models(settings)
        assert result["models"] == ["a-model", "z-model"] and result["count"] == 2
        assert srv.requests[0]["path"] == "/v1/models"
        # base URL given as the full chat/completions endpoint still resolves /models
        result2 = list_models({"base_url": srv.base_url + "/chat/completions", "api_key": "sk-test", "timeout": 5})
        assert result2["count"] == 2
        # 404 on /models falls through to Ollama /api/tags (also 404 here) -> AIError
        with pytest.raises(AIError):
            list_models({"base_url": "http://127.0.0.1:1/v1", "timeout": 2})
    finally:
        srv.close()


def test_agent_ai_management_and_history(tmp_path, monkeypatch):
    from ttlx_agent.agent import Agent

    monkeypatch.setenv("TTLX_DATA_DIR", str(tmp_path))
    (tmp_path / "runs").mkdir(exist_ok=True)
    events = []
    agent = Agent(emit=lambda e, p: events.append((e, p)))
    try:
        ai = agent.ai_config()
        assert len(ai["sites"]) == 1
        ai = agent.ai_site_save({"id": "s2", "name": "测试站点", "base_url": "https://example.invalid/v1"})
        ai = agent.ai_key_add("s2", "测试 Key", "sk-unit-test-secret-0001")
        assert "sk-unit-test-secret-0001" not in json.dumps(ai)
        ai = agent.ai_model_add("s2", "test-model", price_in=1.0, price_out=2.0)
        ai = agent.ai_model_activate("s2", "test-model")
        ai = agent.ai_site_activate("s2")
        assert ai["active_site"] == "s2" and ai["model"] == "test-model"
        assert agent.config.ai["api_key"] == "sk-unit-test-secret-0001"
        # failed test_ai call is returned gracefully and does not crash
        bad = agent.test_ai({"base_url": "http://127.0.0.1:1/v1", "timeout": 5, "max_retries": 0})
        assert bad["ok"] is False
        # the failed test call is persisted too (status=error, purpose=test)
        failed = agent.ai_calls()["items"]
        assert len(failed) == 1 and failed[0]["status"] == "error" and failed[0]["purpose"] == "test"
        # record one manual call then query history/stats/detail/clear
        agent.ai_log.finish({
            "call_id": "ai-test-1", "started_at": "2026-12-30T12:00:00", "finished_at": "2026-12-30T12:00:02",
            "site_id": "s2", "site_name": "测试站点", "model": "test-model", "purpose": "choice", "status": "ok",
            "latency_ms": 2000, "first_token_ms": 300, "prompt_tokens": 10, "completion_tokens": 20,
            "reasoning_tokens": 5, "total_tokens": 30, "cost": 0.00005, "usage_estimated": False,
            "reasoning_text": "思考内容", "content_text": "最终答案", "request_preview": "题干",
        })
        calls = agent.ai_calls()
        assert calls["total"] == 2 and calls["items"][0]["call_id"] == "ai-test-1"
        assert calls["stats"]["calls"] == 2 and calls["stats"]["errors"] == 1 and calls["stats"]["total_tokens"] == 30
        detail = agent.ai_call_detail("ai-test-1")
        assert detail["reasoning_text"] == "思考内容" and detail["content_text"] == "最终答案"
        cleared = agent.ai_calls_clear()
        assert cleared["removed"] == 2 and cleared["stats"]["calls"] == 0
        with pytest.raises(Exception):
            agent.ai_call_detail("missing")
        # events from configure_ai are forwarded through Agent.emit
        assert agent.ai_site_activate("s2")["active_site"] == "s2"
        assert any(e == "config_updated" for e, _ in events)
    finally:
        agent.shutdown()
        agent.ai_cache.close()


def test_agent_solve_streams_events_and_persists_call(tmp_path, monkeypatch):
    """Real Agent + real ai.solve_question against a local SSE server."""
    from ttlx_agent.agent import Agent

    monkeypatch.setenv("TTLX_DATA_DIR", str(tmp_path))
    (tmp_path / "runs").mkdir(exist_ok=True)
    srv = _SSEServer(
        reasoning="先判断 A、B、C、D 四个选项。",
        content=json.dumps({"answer": "B", "explanation": "乙正确。", "mnemonic": "选乙", "confidence": 0.9}, ensure_ascii=False),
        usage={"prompt_tokens": 210, "completion_tokens": 60, "total_tokens": 270, "completion_tokens_details": {"reasoning_tokens": 24}},
    )
    events = []
    agent = Agent(emit=lambda e, p: events.append((e, p)))
    try:
        agent.config.update({"ai": {"base_url": srv.base_url, "api_key": "sk-test", "model": "mock-reasoner", "stream": True, "max_retries": 0, "timeout": 10}})
        opts = ["A. 甲", "B. 乙", "C. 丙", "D. 丁"]
        rec = agent.ai_solver("流式测试题干", opts, agent.config.ai_settings_for(), agent.ai_cache, use_cache=False)
        assert rec["answer"] == "B" and rec["pick"] == "乙"
        names = [e for e, _ in events]
        assert "ai_call_start" in names and "ai_reasoning_delta" in names and "ai_content_delta" in names
        assert "ai_usage" in names and "ai_call_end" in names
        assert "".join(p["text"] for e, p in events if e == "ai_reasoning_delta") == "先判断 A、B、C、D 四个选项。"
        end = next(p for e, p in events if e == "ai_call_end")
        assert end["status"] == "ok" and end["total_tokens"] == 270 and end["reasoning_tokens"] == 24
        calls = agent.ai_calls()
        assert calls["total"] == 1
        item = calls["items"][0]
        assert item["purpose"] == "choice" and item["model"] == "mock-reasoner" and item["total_tokens"] == 270
        assert item["reasoning_chars"] == len("先判断 A、B、C、D 四个选项。")
        assert calls["stats"]["calls"] == 1 and calls["stats"]["total_tokens"] == 270
        detail = agent.ai_call_detail(item["call_id"])
        assert detail["content_text"].startswith("{") and "乙正确" in detail["content_text"]
        assert detail["request_preview"] == "流式测试题干"
        st = agent.status()
        assert st["ai"]["site_name"] == "默认站点" and st["ai"]["usage"]["calls"] == 1
    finally:
        srv.close()
        agent.shutdown()
        agent.ai_cache.close()
