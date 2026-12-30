"""End-to-end test of the Rust<->Python JSON Lines protocol."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_bridge_ping_status_and_shutdown(tmp_path):
    env = dict(os.environ)
    env.update({
        "TTLX_HOME": str(tmp_path),
        "TTLX_LEGACY_DIR": str(tmp_path / "_no_legacy"),
        "PYTHONPATH": str(ROOT),
        "PYTHONUTF8": "1",
        "PYTHONIOENCODING": "utf-8",
    })
    requests = "\n".join([
        json.dumps({"id": 1, "cmd": "ping"}),
        json.dumps({"id": 2, "cmd": "status"}),
        json.dumps({"id": 3, "cmd": "get_bank"}),
        json.dumps({"id": 4, "cmd": "shutdown"}),
    ]) + "\n"
    cp = subprocess.run(
        [sys.executable, "-u", "-m", "ttlx_agent", "bridge"],
        input=requests.encode("utf-8"), capture_output=True, cwd=str(ROOT), env=env, timeout=60,
    )
    assert cp.returncode == 0, cp.stderr.decode("utf-8", errors="replace")
    messages = [json.loads(line) for line in cp.stdout.decode("utf-8").splitlines() if line.strip()]
    events = [m for m in messages if m.get("type") == "event"]
    responses = {m["id"]: m for m in messages if m.get("type") == "response"}
    assert any(e["event"] == "ready" for e in events)
    assert responses[1]["ok"] and responses[1]["data"]["pong"] is True
    st = responses[2]["data"]
    assert responses[2]["ok"] and st["version"] == "1.5.0"
    assert st["bank"]["stats"]["questions"] == 0
    assert isinstance(st["client"]["installed"], bool)
    bank = responses[3]["data"]
    assert responses[3]["ok"] and bank["papers"] == [] and bank["stats"]["explained"] == 0
    assert responses[4]["ok"] and responses[4]["data"]["bye"] is True
    # Protocol stream must stay pure JSON lines: every non-empty stdout line parsed above.
    assert len(messages) >= 5


def test_bridge_rejects_bad_json_and_unknown_command(tmp_path):
    env = dict(os.environ)
    env.update({"TTLX_HOME": str(tmp_path), "TTLX_LEGACY_DIR": str(tmp_path / "_no_legacy"), "PYTHONPATH": str(ROOT), "PYTHONUTF8": "1"})
    requests = "not json\n" + json.dumps({"id": 7, "cmd": "no_such_command"}) + "\n" + json.dumps({"id": 8, "cmd": "shutdown"}) + "\n"
    cp = subprocess.run([sys.executable, "-u", "-m", "ttlx_agent", "bridge"], input=requests.encode("utf-8"), capture_output=True, cwd=str(ROOT), env=env, timeout=60)
    assert cp.returncode == 0
    msgs = [json.loads(l) for l in cp.stdout.decode("utf-8").splitlines() if l.strip()]
    res = [m for m in msgs if m.get("type") == "response"]
    bad = next(m for m in res if m.get("id") is None)
    assert bad["ok"] is False and bad["error"]["code"] == "bad_request"
    unknown = next(m for m in res if m.get("id") == 7)
    assert unknown["ok"] is False and "未知命令" in unknown["error"]["message"]


def test_bridge_toolbox_commands(tmp_path):
    from ttlx_agent.codec import codec_encode, format_edit_text

    home = tmp_path / "home"
    home.mkdir()
    target = tmp_path / "Edge"
    original_lines = ["第一项□A□1", "第二项□B□2"]
    codec_encode(target, format_edit_text(original_lines))
    original_raw = target.read_bytes()
    env = dict(os.environ)
    env.update({"TTLX_HOME": str(home), "TTLX_LEGACY_DIR": str(tmp_path / "_no_legacy"), "PYTHONPATH": str(ROOT), "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"})
    modified = original_lines + ["新增项□C□3"]
    requests = "\n".join([
        json.dumps({"id": 11, "cmd": "edge_guard_status"}),
        json.dumps({"id": 12, "cmd": "codec_open", "params": {"path": str(target)}}),
        json.dumps({"id": 13, "cmd": "codec_encode", "params": {"target": str(target), "text": format_edit_text(modified), "edit_path": str(tmp_path / "Edge.edit.txt")}}),
        json.dumps({"id": 14, "cmd": "shutdown"}),
    ]) + "\n"
    cp = subprocess.run([sys.executable, "-u", "-m", "ttlx_agent", "bridge"], input=requests.encode("utf-8"), capture_output=True, cwd=str(ROOT), env=env, timeout=60)
    assert cp.returncode == 0, cp.stderr.decode("utf-8", errors="replace")
    msgs = [json.loads(l) for l in cp.stdout.decode("utf-8").splitlines() if l.strip()]
    responses = {m["id"]: m for m in msgs if m.get("type") == "response"}
    assert responses[11]["ok"] and responses[11]["data"]["active"] is False
    opened = responses[12]["data"]
    assert responses[12]["ok"] and opened["kind"] == "encoded" and opened["count"] == 2
    assert opened["text"].splitlines() == original_lines
    assert (tmp_path / "Edge.edit.txt").is_file()
    encoded = responses[13]["data"]
    assert responses[13]["ok"] and encoded["ok"] and encoded["verification"] == "passed"
    assert encoded["modified"] is True and encoded["count"] == 3
    assert (tmp_path / "Edge.bak").read_bytes() == original_raw
    from ttlx_agent.codec import decode_raw

    assert decode_raw(target.read_bytes()).items == modified
    assert responses[14]["ok"] and responses[14]["data"]["bye"] is True
