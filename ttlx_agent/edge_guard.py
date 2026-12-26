"""Edge practice-compatibility guard.

Ported from ``EdgePracticeGuard.ps1``.  While a practice session is running,
the TTLX client may close Microsoft Edge automatically.  This guard temporarily
suspends only the TTLX practice process (``NtSuspendProcess`` through the
standard-library :mod:`ttlx_agent.winproc` helpers), opens Edge if needed,
keeps any new TTLX process suspended, and resumes everything once Edge has
been closed for ~2 seconds or the user stops the guard.  It never edits files,
the registry or exam data.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import os
import subprocess
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from .winproc import find_processes, process_ids_by_name


class EdgeGuardError(RuntimeError):
    pass


def _default_edge_candidates() -> list[Path]:
    candidates: list[Path] = []
    for env in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        base = os.environ.get(env)
        if base:
            candidates.append(Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe")
    candidates.append(Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"))
    seen: set[str] = set()
    out: list[Path] = []
    for c in candidates:
        key = str(c).casefold()
        if key not in seen:
            seen.add(key)
            out.append(c)
    return out


def count_edge_windows(edge_process_name: str = "msedge") -> int:
    """Count visible, titled top-level windows owned by msedge.exe processes."""
    if os.name != "nt":
        return 0
    try:
        pids = set(process_ids_by_name([edge_process_name]))
        if not pids:
            return 0
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
        user32.GetWindowThreadProcessId.restype = wt.DWORD
        user32.IsWindowVisible.argtypes = [wt.HWND]
        user32.IsWindowVisible.restype = wt.BOOL
        user32.GetWindowTextLengthW.argtypes = [wt.HWND]
        user32.GetWindowTextLengthW.restype = ctypes.c_int
        count = 0
        proc_type = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)

        def callback(hwnd: int, _lparam: int) -> bool:
            nonlocal count
            try:
                pid = wt.DWORD()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                if int(pid.value) in pids and user32.IsWindowVisible(hwnd) and user32.GetWindowTextLengthW(hwnd) > 0:
                    count += 1
            except Exception:
                pass
            return True

        user32.EnumWindows(proc_type(callback), 0)
        return count
    except Exception:
        return 0


class EdgeGuard:
    def __init__(
        self,
        emit: Callable[[str, dict[str, Any]], None] | None = None,
        *,
        process_name: str = "TTStuentExam",
        edge_candidates: list[Path] | None = None,
        poll_interval: float = 0.5,
        edge_wait_seconds: float = 18.0,
        empty_checks_required: int = 4,
        process_iter: Callable[[], list[Any]] | None = None,
        window_counter: Callable[[], int] | None = None,
        launcher: Callable[[Path], Any] | None = None,
    ):
        self.emit = emit or (lambda _event, _payload: None)
        self.process_name = process_name
        self._names = {process_name.casefold(), (process_name + ".exe").casefold()}
        self._edge_candidates = edge_candidates or _default_edge_candidates()
        self.poll_interval = float(poll_interval)
        self.edge_wait_seconds = float(edge_wait_seconds)
        self.empty_checks_required = int(empty_checks_required)
        self._process_iter = process_iter or self._default_process_iter
        self._window_counter = window_counter or count_edge_windows
        self._launcher = launcher or self._default_launcher
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._active = False
        self._suspended: dict[int, Any] = {}
        self._logs: deque[dict[str, str]] = deque(maxlen=100)
        self._last_message = ""
        self._started_at: str | None = None
        self._started_mono: float | None = None
        self._last_edge_count = 0

    # ------------------------------------------------------------------ defaults
    def _default_process_iter(self) -> list[Any]:
        return find_processes([self.process_name])

    def _default_launcher(self, path: Path) -> Any:
        return subprocess.Popen([str(path)], close_fds=True)

    def _find_edge_exe(self) -> Path | None:
        for c in self._edge_candidates:
            try:
                if Path(c).is_file():
                    return Path(c)
            except OSError:
                continue
        return None

    # ------------------------------------------------------------------ state / events
    @property
    def active(self) -> bool:
        with self._lock:
            return self._active

    def status(self) -> dict[str, Any]:
        with self._lock:
            elapsed = int(time.monotonic() - self._started_mono) if self._active and self._started_mono else 0
            exe = self._find_edge_exe()
            return {
                "active": self._active,
                "suspended_pids": sorted(int(p) for p in self._suspended),
                "suspended_count": len(self._suspended),
                "edge_windows": self._last_edge_count,
                "started_at": self._started_at,
                "elapsed": elapsed,
                "last_message": self._last_message,
                "logs": [dict(x) for x in self._logs],
                "edge_exe": str(exe) if exe else "",
                "process_name": self.process_name,
            }

    def _publish(self) -> None:
        try:
            self.emit("edge_guard", self.status())
        except Exception:
            pass

    def _log(self, text: str, level: str = "info") -> None:
        entry = {"time": datetime.now().strftime("%H:%M:%S"), "level": level, "text": text}
        with self._lock:
            self._logs.append(entry)
            self._last_message = text
        self._publish()

    # ------------------------------------------------------------------ suspend / resume
    def _suspend_practice(self) -> None:
        try:
            procs = self._process_iter()
        except Exception as exc:
            self._log(f"枚举练习客户端失败：{exc}", "error")
            return
        for p in procs:
            try:
                pid = int(p.pid)
                with self._lock:
                    already = pid in self._suspended
                if already:
                    continue
                p.suspend()
                with self._lock:
                    self._suspended[pid] = p
                self._log(f"已暂停练习客户端 {self.process_name} (PID {pid})")
            except Exception as exc:
                try:
                    pid_txt = str(p.pid)
                except Exception:
                    pid_txt = "?"
                self._log(f"暂停练习客户端 PID {pid_txt} 失败：{exc}", "error")

    def _resume_all(self) -> None:
        with self._lock:
            items = list(self._suspended.items())
            self._suspended.clear()
        for pid, p in items:
            try:
                name = ""
                try:
                    name = str(p.name())
                except Exception:
                    name = self.process_name
                alive = True
                try:
                    alive = bool(p.is_running())
                except Exception:
                    alive = True
                if alive and name.casefold() in self._names:
                    p.resume()
                    self._log(f"已恢复练习客户端 {self.process_name} (PID {pid})")
                else:
                    self._log(f"练习客户端 PID {pid} 已退出，无需恢复")
            except Exception as exc:
                # A process that vanished is fine; anything else is surfaced.
                if type(exc).__name__ in {"NoSuchProcess", "ZombieProcess"}:
                    self._log(f"练习客户端 PID {pid} 已退出，无需恢复")
                else:
                    self._log(f"恢复练习客户端 PID {pid} 失败：{exc}", "error")

    # ------------------------------------------------------------------ public control
    def start(self) -> dict[str, Any]:
        with self._lock:
            if self._active:
                return self.status()
            try:
                procs = self._process_iter()
            except Exception as exc:
                raise EdgeGuardError(f"无法枚举进程：{exc}") from exc
            if not procs:
                raise EdgeGuardError(f"未检测到 {self.process_name} 练习客户端。请先打开天天乐学并进入练习，再启动 Edge 练习保护。")
            windows = 0
            try:
                windows = int(self._window_counter())
            except Exception:
                windows = 0
            if windows == 0 and self._find_edge_exe() is None:
                raise EdgeGuardError("找不到 Microsoft Edge（msedge.exe），无法启动练习保护")
            self._stop_event.clear()
            self._active = True
            self._suspended.clear()
            self._logs.clear()
            self._started_at = datetime.now().isoformat(timespec="seconds")
            self._started_mono = time.monotonic()
            self._last_edge_count = windows
            self._last_message = "正在启动保护…"
            self._thread = threading.Thread(target=self._run, name="ttlx-edge-guard", daemon=True)
            thread = self._thread
        thread.start()
        self._log("Edge 练习保护已启动")
        return self.status()

    def stop(self) -> dict[str, Any]:
        with self._lock:
            thread = self._thread
            was_active = self._active
        if was_active or (thread is not None and thread.is_alive()):
            self._stop_event.set()
            if thread is not None and thread is not threading.current_thread():
                thread.join(timeout=3.5)
            # Safety net: never leave a practice process suspended if the worker is stuck.
            with self._lock:
                stuck = bool(self._suspended)
            if stuck:
                self._resume_all()
            with self._lock:
                self._active = False
            self._publish()
        return self.status()

    def emergency_resume(self) -> None:
        self._stop_event.set()
        self._resume_all()
        with self._lock:
            self._active = False

    # ------------------------------------------------------------------ worker
    def _run(self) -> None:
        try:
            self._suspend_practice()
            if self._stop_event.wait(0.4):
                return
            self._suspend_practice()
            windows = int(self._window_counter())
            with self._lock:
                self._last_edge_count = windows
            if windows == 0:
                exe = self._find_edge_exe()
                if exe is None:
                    raise EdgeGuardError("找不到 Microsoft Edge（msedge.exe）")
                self._log("正在打开 Edge …")
                self._launcher(exe)
                opened = False
                deadline = time.monotonic() + self.edge_wait_seconds
                while time.monotonic() < deadline and not self._stop_event.is_set():
                    if self._stop_event.wait(0.3):
                        break
                    self._suspend_practice()
                    count = int(self._window_counter())
                    with self._lock:
                        self._last_edge_count = count
                    if count > 0:
                        opened = True
                        break
                if self._stop_event.is_set():
                    return
                if opened:
                    self._log("Edge 已打开，正在保护中…")
                else:
                    self._log("未能检测到 Edge 窗口，请手动双击 Edge 图标；保护会继续。", "warn")
            else:
                self._log("检测到 Edge 已打开，正在保护中…")
            empty_checks = 0
            while not self._stop_event.is_set():
                if self._stop_event.wait(self.poll_interval):
                    break
                self._suspend_practice()
                count = int(self._window_counter())
                with self._lock:
                    self._last_edge_count = count
                if count == 0:
                    empty_checks += 1
                    if empty_checks >= self.empty_checks_required:
                        self._log("Edge 已关闭。")
                        break
                else:
                    empty_checks = 0
            if self._stop_event.is_set():
                self._log("已手动结束 Edge 练习保护。")
        except Exception as exc:
            self._log(f"出错：{exc}", "error")
        finally:
            self._resume_all()
            with self._lock:
                self._active = False
                self._last_edge_count = 0
                self._thread = None
            self._log("练习客户端已恢复，可以继续答题了。")
            self._publish()
