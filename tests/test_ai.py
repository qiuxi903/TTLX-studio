import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from ttlx_agent.ai import (
    AICache,
    AIError,
    build_messages,
    chat_completion,
    endpoint_for,
    parse_answer,
    solve_question,
    test_connection as probe_ai_connection,
)


class _Server:
    def __init__(self, replies):
        self.replies = list(replies)
        self.requests = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                outer.requests.append({"path": self.path, "headers": dict(self.headers), "body": body})
                reply = outer.replies.pop(0) if outer.replies else (500, {"error": {"message": "no reply"}})
                if reply == "drop":
                    # Emulate a relay closing the TCP connection before sending
                    # any HTTP response (the cause of WinError 10054).
                    self.close_connection = True
                    try:
                        self.connection.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
                    return
                status, payload = reply
                data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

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


def _ok(content):
    return {"model": "mock-model", "choices": [{"message": {"content": content}}], "usage": {"total_tokens": 10}}


def _reasoning_truncated():
    # Shape observed from the configured relay: a reasoning model returns HTTP
    # 200 and finish_reason=length with no final content when the cap is tiny.
    return {
        "model": "reasoning-model",
        "choices": [
            {
                "finish_reason": "length",
                "message": {"role": "assistant", "content": "", "reasoning_content": "Still thinking about the request"},
            }
        ],
        "usage": {"completion_tokens": 16, "completion_tokens_details": {"reasoning_tokens": 16}},
    }


def test_endpoint_for():
    assert endpoint_for("https://api.deepseek.com/v1") == "https://api.deepseek.com/v1/chat/completions"
    assert endpoint_for("https://api.deepseek.com/v1/") == "https://api.deepseek.com/v1/chat/completions"
    assert endpoint_for("http://127.0.0.1:11434/v1") == "http://127.0.0.1:11434/v1/chat/completions"
    assert endpoint_for("https://x.example/v1/chat/completions") == "https://x.example/v1/chat/completions"
    with pytest.raises(AIError):
        endpoint_for("")


def test_parse_answer_json_and_validation():
    opts = ["A. 甲", "B. 乙", "C. 丙", "D. 丁"]
    r = parse_answer('```json\n{"answer":"C","explanation":"因为丙正确。","mnemonic":"丙对","confidence":0.9}\n```', opts)
    assert r["answer"] == "C" and r["pick"] == "丙" and r["explanation"] == "因为丙正确。" and r["confidence"] == 0.9
    r2 = parse_answer('答案是 B，因为乙。', opts)
    assert r2["answer"] == "B" and r2["pick"] == "乙"
    with pytest.raises(AIError):
        parse_answer('{"answer":"Z","explanation":"x"}', opts)
    with pytest.raises(AIError):
        parse_answer("完全无法解析的输出", opts)


def test_chat_completion_retries_and_auth_header():
    srv = _Server([(500, {"error": {"message": "temporary"}}), (200, _ok('{"answer":"A","explanation":"ok","mnemonic":"m"}'))])
    try:
        settings = {"base_url": srv.base_url, "model": "mock-model", "api_key": "sk-test", "timeout": 10, "max_retries": 1, "temperature": 0.1}
        content, meta = chat_completion(build_messages("测试题干", ["A. 对", "B. 错", "C. 无", "D. 无2"]), settings)
        assert "answer" in content and meta["model"] == "mock-model"
        assert len(srv.requests) == 2
        assert srv.requests[0]["path"] == "/v1/chat/completions"
        assert srv.requests[0]["headers"].get("Authorization") == "Bearer sk-test"
        assert srv.requests[0]["body"]["model"] == "mock-model"
    finally:
        srv.close()


def test_chat_completion_auth_error_is_fatal_without_retry():
    srv = _Server([(401, {"error": {"message": "invalid api key"}})])
    try:
        settings = {"base_url": srv.base_url, "model": "m", "api_key": "bad", "timeout": 5, "max_retries": 2}
        with pytest.raises(AIError) as ei:
            chat_completion([{"role": "user", "content": "hi"}], settings)
        assert ei.value.fatal and ei.value.status == 401 and "invalid api key" in str(ei.value)
        assert len(srv.requests) == 1
    finally:
        srv.close()


def test_solve_question_uses_cache(tmp_path):
    srv = _Server([(200, _ok('{"answer":"B","explanation":"乙正确。","mnemonic":"选乙"}'))])
    try:
        settings = {"base_url": srv.base_url, "model": "mock-model", "api_key": "", "timeout": 5, "max_retries": 0}
        cache = AICache(tmp_path / "ai_cache.json")
        opts = ["A. 甲", "B. 乙", "C. 丙", "D. 丁"]
        first = solve_question("这是一道缓存测试题", opts, settings, cache)
        assert first["answer"] == "B" and first["pick"] == "乙" and first["source"] == "ai"
        assert len(srv.requests) == 1
        second = solve_question("这是一道缓存测试题", opts, settings, cache)
        assert second["answer"] == "B" and second["source"] == "ai-cache" and second["cached"] is True
        assert len(srv.requests) == 1
        # Same stem with reordered options: cached pick is remapped to the new letter.
        reordered = ["A. 乙", "B. 甲", "C. 丙", "D. 丁"]
        third = solve_question("这是一道缓存测试题", reordered, settings, cache)
        assert third["answer"] == "A" and third["pick"] == "乙"
    finally:
        srv.close()


def test_connection_probe_allows_room_for_reasoning_models():
    srv = _Server([(200, _ok("OK"))])
    try:
        settings = {"base_url": srv.base_url, "model": "reasoning-alias", "api_key": "sk-test", "timeout": 10, "max_retries": 0}
        result = probe_ai_connection(settings)
        assert result["ok"] is True and result["reply"] == "OK"
        # The old probe sent max_tokens=16: the reasoning phase consumed it all
        # and the UI reported "AI 返回了空内容" for a healthy endpoint.
        assert len(srv.requests) == 1
        assert srv.requests[0]["body"]["max_tokens"] >= 128
        assert srv.requests[0]["headers"].get("Authorization") == "Bearer sk-test"
    finally:
        srv.close()


def test_connection_probe_retries_a_dropped_socket_even_when_ui_sends_zero_retries():
    srv = _Server(["drop", (200, _ok("OK"))])
    try:
        settings = {"base_url": srv.base_url, "model": "mock-model", "api_key": "sk-test", "timeout": 10, "max_retries": 0}
        result = probe_ai_connection(settings)
        assert result["ok"] is True and result["reply"] == "OK"
        assert len(srv.requests) == 2
    finally:
        srv.close()


def test_chat_completion_grows_output_budget_when_reasoning_uses_it_all():
    srv = _Server([(200, _reasoning_truncated()), (200, _ok("OK"))])
    try:
        settings = {"base_url": srv.base_url, "model": "reasoning-model", "api_key": "sk-test", "timeout": 10, "max_retries": 2}
        content, meta = chat_completion([{"role": "user", "content": "hi"}], settings, max_tokens=64)
        assert content == "OK"
        assert [r["body"]["max_tokens"] for r in srv.requests] == [64, 128]
        assert meta["finish_reason"] is None
    finally:
        srv.close()


def test_chat_completion_explains_reasoning_truncation_when_budget_cannot_grow_more():
    srv = _Server([(200, _reasoning_truncated()), (200, _reasoning_truncated())])
    try:
        settings = {"base_url": srv.base_url, "model": "reasoning-model", "api_key": "sk-test", "timeout": 10, "max_retries": 1}
        with pytest.raises(AIError) as ei:
            chat_completion([{"role": "user", "content": "hi"}], settings, max_tokens=64)
        message = str(ei.value)
        assert "推理模型" in message and "max_tokens=128" in message and "finish_reason=length" in message
        assert ei.value.fatal is False
        assert [r["body"]["max_tokens"] for r in srv.requests] == [64, 128]
    finally:
        srv.close()


def _length_partial(content="已经写出的部分解析……"):
    return {
        "model": "reasoning-model",
        "choices": [
            {
                "finish_reason": "length",
                "message": {"role": "assistant", "content": content, "reasoning_content": "Thinking"},
            }
        ],
        "usage": {"completion_tokens": 64},
    }


def test_chat_completion_retries_when_partial_final_content_is_truncated():
    srv = _Server([(200, _length_partial()), (200, _ok("完整的解析结果"))])
    try:
        settings = {"base_url": srv.base_url, "model": "reasoning-model", "api_key": "sk-test", "timeout": 10, "max_retries": 2}
        content, meta = chat_completion([{"role": "user", "content": "写一份长解析"}], settings, max_tokens=64)
        assert content == "完整的解析结果"
        assert [r["body"]["max_tokens"] for r in srv.requests] == [64, 128]
        assert not meta.get("truncated")
        assert meta["max_tokens"] == 128
    finally:
        srv.close()


def test_chat_completion_marks_truncated_when_retries_exhausted_with_partial_content():
    srv = _Server([(200, _length_partial("部分内容")), (200, _length_partial("更多部分内容"))])
    try:
        settings = {"base_url": srv.base_url, "model": "reasoning-model", "api_key": "sk-test", "timeout": 10, "max_retries": 1}
        content, meta = chat_completion([{"role": "user", "content": "写一份长解析"}], settings, max_tokens=64)
        assert content == "更多部分内容"
        assert meta["truncated"] is True and meta["finish_reason"] == "length"
        assert meta["max_tokens"] == 128
    finally:
        srv.close()
