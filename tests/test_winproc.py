"""Runtime portability checks: native process APIs and dependencies shipped in-tree."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from ttlx_agent.automation import TTLXClient
from ttlx_agent.edge_guard import EdgeGuard, count_edge_windows
from ttlx_agent.winproc import WindowsProcess, find_processes, iter_processes, process_ids_by_name
from ttlx_agent import wlks

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="Windows process APIs")


@windows_only
def test_native_enumeration_finds_current_process_and_filters_names():
    all_processes = iter_processes()
    assert any(p.pid == os.getpid() and p.name().casefold() == "python.exe" for p in all_processes)
    # Filtering is case-insensitive and accepts the name with or without ".exe".
    filtered = iter_processes(["PYTHON", "python.exe"])
    assert {p.pid for p in filtered} == {p.pid for p in all_processes if p.name().casefold() == "python.exe"}
    assert os.getpid() in process_ids_by_name(["Python"])
    assert any(p.pid == os.getpid() for p in find_processes(["python.exe"]))


@windows_only
def test_native_process_wrapper_reports_exited_child():
    child = subprocess.Popen([sys.executable, "-S", "-c", "import time; time.sleep(30)"])
    proc = WindowsProcess(child.pid, Path(sys.executable).name)
    try:
        assert proc.is_running() is True
        child.terminate()
        child.wait(timeout=3)
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline and proc.is_running():
            time.sleep(0.02)
        assert proc.is_running() is False
    finally:
        proc.close()
        if child.poll() is None:
            child.kill()
            child.wait(timeout=3)


@windows_only
def test_process_queries_work_without_psutil_installed():
    # These are the three call sites that raised ModuleNotFoundError before.
    client = TTLXClient({"process_name": "TTLX-Process-Name-That-Does-Not-Exist"})
    assert client._process_ids() == []
    found = wlks.find_wlks_process()
    assert found is None or (found["pid"] > 0 and found["name"] == "K_CLIENT.EXE")
    procs = EdgeGuard(process_name="TTLX-Process-Name-That-Does-Not-Exist", emit=lambda *_: None)._default_process_iter()
    assert procs == []
    assert isinstance(count_edge_windows("ttlx-no-such-browser"), int)


def test_runtime_dependencies_are_bundled_with_agent():
    import comtypes
    import pymysql
    import ttlx_agent

    vendor = (Path(ttlx_agent.__file__).resolve().parent / "_vendor").resolve()
    assert Path(comtypes.__file__).resolve().is_relative_to(vendor)
    assert Path(pymysql.__file__).resolve().is_relative_to(vendor)
    # UI Automation bindings are pre-generated so the first offline run does not need to write them.
    gen = vendor / "comtypes" / "gen"
    assert (gen / "__init__.py").is_file()
    assert (gen / "UIAutomationClient.py").is_file()
