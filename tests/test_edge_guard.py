"""Edge practice-compatibility guard tests (fake processes; no real Edge is opened)."""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

import pytest

from ttlx_agent.agent import Agent, AgentError
from ttlx_agent.config import Config
from ttlx_agent.edge_guard import EdgeGuard, EdgeGuardError
from ttlx_agent.winproc import WindowsProcess

class FakeProc:
    def __init__(self, pid: int, name: str = "TTStuentExam.exe"):
        self.pid = pid
        self._name = name
        self.info = {"pid": pid, "name": name}
        self.suspended = False
        self.alive = True
        self.suspend_calls = 0
        self.resume_calls = 0
        self.fail_suspend = False

    def name(self):
        return self._name

    def is_running(self):
        return self.alive

    def suspend(self):
        if self.fail_suspend:
            raise RuntimeError("access denied")
        self.suspend_calls += 1
        self.suspended = True

    def resume(self):
        self.resume_calls += 1
        self.suspended = False


class Counter:
    def __init__(self, value=0):
        self.value = value

    def __call__(self):
        return self.value


def wait_until(predicate, timeout=3.0, interval=0.02):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return predicate()


def _fake_edge(tmp_path):
    p = tmp_path / "msedge.exe"
    p.write_bytes(b"fake")
    return [p]


def test_guard_suspends_and_resumes_when_edge_closes(tmp_path):
    proc = FakeProc(1234)
    windows = Counter(0)
    launched = []
    events = []

    def launch(path):
        launched.append(path)
        windows.value = 1  # a real Edge window appears after launch

    guard = EdgeGuard(
        emit=lambda event, payload: events.append((event, payload)),
        edge_candidates=_fake_edge(tmp_path), poll_interval=0.03, edge_wait_seconds=1.0,
        empty_checks_required=3, process_iter=lambda: [proc], window_counter=windows, launcher=launch,
    )
    st = guard.start()
    assert st["active"] is True
    assert wait_until(lambda: proc.suspended), "practice process should be suspended"
    assert wait_until(lambda: guard.status()["last_message"].startswith("Edge 已打开")), guard.status()["logs"]
    assert len(launched) == 1 and launched[0] == tmp_path / "msedge.exe"
    mid = guard.status()
    assert mid["active"] is True and mid["suspended_pids"] == [1234] and mid["edge_windows"] == 1
    # While Edge stays open the client remains suspended and only suspended once.
    time.sleep(0.15)
    assert proc.suspended and proc.suspend_calls == 1 and proc.resume_calls == 0
    # Close Edge: after the configured empty checks the guard resumes the client.
    windows.value = 0
    assert wait_until(lambda: not guard.active, timeout=3.0), guard.status()["logs"]
    assert proc.suspended is False and proc.resume_calls >= 1
    final = guard.status()
    assert final["active"] is False and final["suspended_pids"] == []
    texts = [x["text"] for x in final["logs"]]
    assert any("已暂停练习客户端" in t for t in texts)
    assert any("Edge 已关闭" in t for t in texts)
    assert any("已恢复练习客户端" in t for t in texts)
    assert any(e[0] == "edge_guard" and e[1]["active"] is False for e in events)


def test_guard_with_existing_edge_and_manual_stop(tmp_path):
    proc = FakeProc(2222)
    windows = Counter(1)
    launched = []
    guard = EdgeGuard(
        edge_candidates=_fake_edge(tmp_path), poll_interval=0.03, edge_wait_seconds=0.5,
        empty_checks_required=3, process_iter=lambda: [proc], window_counter=windows, launcher=launched.append,
    )
    guard.start()
    assert wait_until(lambda: proc.suspended)
    assert wait_until(lambda: "检测到 Edge 已打开" in guard.status()["last_message"])
    assert launched == []
    final = guard.stop()
    assert final["active"] is False and proc.suspended is False and proc.resume_calls >= 1
    assert any("已手动结束" in x["text"] for x in final["logs"])
    assert guard.stop()["active"] is False  # idempotent


def test_guard_also_suspends_new_practice_processes(tmp_path):
    first = FakeProc(3001)
    second = FakeProc(3002)
    procs = [first]
    windows = Counter(1)
    guard = EdgeGuard(
        edge_candidates=_fake_edge(tmp_path), poll_interval=0.03, edge_wait_seconds=0.5,
        empty_checks_required=3, process_iter=lambda: list(procs), window_counter=windows, launcher=lambda p: None,
    )
    guard.start()
    assert wait_until(lambda: first.suspended)
    procs.append(second)
    assert wait_until(lambda: second.suspended), "new TTLX process should also be suspended while guarding"
    assert set(guard.status()["suspended_pids"]) == {3001, 3002}
    final = guard.stop()
    assert not first.suspended and not second.suspended and final["suspended_pids"] == []


def test_guard_start_validation_errors(tmp_path):
    windows = Counter(1)
    guard = EdgeGuard(edge_candidates=[tmp_path / "missing.exe"], process_iter=lambda: [], window_counter=windows)
    with pytest.raises(EdgeGuardError) as ei:
        guard.start()
    assert "未检测到" in str(ei.value) and guard.active is False
    proc = FakeProc(4001)
    guard2 = EdgeGuard(edge_candidates=[tmp_path / "missing.exe"], process_iter=lambda: [proc], window_counter=Counter(0))
    with pytest.raises(EdgeGuardError) as ei2:
        guard2.start()
    assert "找不到 Microsoft Edge" in str(ei2.value) and guard2.active is False and not proc.suspended


class _ActiveGuardStub:
    active = True

    def status(self):
        return {"active": True, "suspended_pids": [1], "suspended_count": 1, "edge_windows": 1, "logs": []}


def test_agent_refuses_to_operate_client_while_guard_active(tmp_path, monkeypatch):
    monkeypatch.setenv("TTLX_HOME", str(tmp_path))
    monkeypatch.setenv("TTLX_LEGACY_DIR", str(tmp_path / "_no_legacy"))
    class _DummyBackend:
        def status(self):
            return {"running": False, "installed": True, "answer_root": str(tmp_path), "paper_dirs": [], "latest_paper": None}

    agent = Agent(config=Config(tmp_path / "config.json"), backend=_DummyBackend())
    agent.edge_guard = _ActiveGuardStub()
    with pytest.raises(AgentError) as ei:
        agent.scan(total=1)
    assert "Edge 练习保护正在运行" in str(ei.value)
    with pytest.raises(AgentError):
        agent.answer()
    st = agent.status()
    assert st["edge_guard"]["active"] is True


@pytest.mark.skipif(sys.platform != "win32", reason="native process suspend/resume is Windows-specific")
def test_real_native_suspend_and_resume_on_dummy_process(tmp_path):
    heartbeat = tmp_path / "heartbeat.bin"
    writer = (
        "import sys, time\n"
        "from pathlib import Path\n"
        "p = Path(sys.argv[1])\n"
        "while True:\n"
        "    with p.open('ab') as f:\n"
        "        f.write(b'.')\n"
        "        f.flush()\n"
        "    time.sleep(0.02)\n"
    )
    child = subprocess.Popen([sys.executable, "-S", "-c", writer, str(heartbeat)])
    proc = WindowsProcess(child.pid, Path(sys.executable).name)
    try:
        def size():
            return heartbeat.stat().st_size if heartbeat.exists() else 0

        assert wait_until(lambda: size() >= 4, timeout=3.0), "dummy process should be writing heartbeats"
        assert proc.is_running() is True
        proc.suspend()
        time.sleep(0.12)  # let a write already in flight finish before sampling
        frozen_at = size()
        time.sleep(0.4)
        assert size() == frozen_at, "a suspended process must not keep writing heartbeats"
        assert proc.is_running() is True
        proc.resume()
        assert wait_until(lambda: size() > frozen_at, timeout=3.0), "process should write again after resume"
        assert proc.is_running() is True
        assert child.poll() is None
    finally:
        proc.close()
        child.terminate()
        try:
            child.wait(timeout=3)
        except Exception:
            child.kill()
            child.wait(timeout=3)
