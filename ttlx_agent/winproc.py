"""Dependency-free Windows process helpers used by TTLX Studio.

Only the Python standard library is required.  Process names and IDs come from
Toolhelp32; suspend/resume use ``ntdll`` directly.  Suspending opens and keeps
a process handle for the lifetime of the :class:`WindowsProcess` wrapper, so
resuming can never hit a different process that later reused the same PID.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import os
from typing import Iterable


class NoSuchProcess(ProcessLookupError):
    """The process has already exited."""


class AccessDenied(PermissionError):
    """Windows denied access to the process (for example, it is protected)."""


TH32CS_SNAPPROCESS = 0x00000002
PROCESS_SUSPEND_RESUME = 0x0800
SYNCHRONIZE = 0x00100000
WAIT_OBJECT_0 = 0x00000000
WAIT_TIMEOUT = 0x00000102
ERROR_ACCESS_DENIED = 5
ERROR_INVALID_PARAMETER = 87
ERROR_NO_MORE_FILES = 18

if os.name == "nt":
    class _PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", wt.DWORD),
            ("cntUsage", wt.DWORD),
            ("th32ProcessID", wt.DWORD),
            ("th32DefaultHeapID", ctypes.c_size_t),
            ("th32ModuleID", wt.DWORD),
            ("cntThreads", wt.DWORD),
            ("th32ParentProcessID", wt.DWORD),
            ("pcPriClassBase", wt.LONG),
            ("dwFlags", wt.DWORD),
            ("szExeFile", wt.WCHAR * 260),
        ]

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _ntdll = ctypes.WinDLL("ntdll", use_last_error=True)

    _kernel32.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
    _kernel32.CreateToolhelp32Snapshot.restype = wt.HANDLE
    _kernel32.Process32FirstW.argtypes = [wt.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
    _kernel32.Process32FirstW.restype = wt.BOOL
    _kernel32.Process32NextW.argtypes = [wt.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
    _kernel32.Process32NextW.restype = wt.BOOL
    _kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
    _kernel32.OpenProcess.restype = wt.HANDLE
    _kernel32.CloseHandle.argtypes = [wt.HANDLE]
    _kernel32.CloseHandle.restype = wt.BOOL
    _kernel32.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
    _kernel32.WaitForSingleObject.restype = wt.DWORD
    _ntdll.NtSuspendProcess.argtypes = [wt.HANDLE]
    _ntdll.NtSuspendProcess.restype = ctypes.c_int32
    _ntdll.NtResumeProcess.argtypes = [wt.HANDLE]
    _ntdll.NtResumeProcess.restype = ctypes.c_int32

    _INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value


def _last_error(operation: str) -> int:
    return ctypes.get_last_error()


def _format_error(code: int) -> str:
    try:
        return ctypes.FormatError(code).strip() or f"Windows error {code}"
    except Exception:
        return f"Windows error {code}"


def _open_error(pid: int, operation: str, code: int) -> OSError:
    message = f"{operation} PID {pid} 失败：{_format_error(code)}（错误 {code}）"
    if code == ERROR_INVALID_PARAMETER:
        return NoSuchProcess(message)
    if code == ERROR_ACCESS_DENIED:
        return AccessDenied(message)
    return OSError(message)


def _status_error(pid: int, operation: str, status: int) -> OSError:
    code = status & 0xFFFFFFFF
    message = f"{operation} PID {pid} 失败：NTSTATUS 0x{code:08X}"
    if code in {0xC0000008, 0xC000010A}:  # invalid handle / process terminating
        return NoSuchProcess(message)
    if code == 0xC0000022:  # STATUS_ACCESS_DENIED
        return AccessDenied(message)
    return OSError(message)


class WindowsProcess:
    """Minimal process handle with the interface used by the Edge guard."""

    __slots__ = ("pid", "_name", "_handle")

    def __init__(self, pid: int, name: str = "", *, _handle: int | None = None):
        self.pid = int(pid)
        self._name = str(name)
        self._handle = _handle

    @property
    def info(self) -> dict[str, object]:
        return {"pid": self.pid, "name": self._name}

    def name(self) -> str:
        return self._name

    def _ensure_handle(self) -> int:
        if self._handle is not None:
            return self._handle
        if os.name != "nt":
            raise OSError("进程暂停/恢复仅支持 Windows")
        handle = _kernel32.OpenProcess(PROCESS_SUSPEND_RESUME | SYNCHRONIZE, False, self.pid)
        if not handle:
            raise _open_error(self.pid, "打开进程", _last_error("OpenProcess"))
        self._handle = int(handle)
        return self._handle

    def suspend(self) -> None:
        handle = self._ensure_handle()
        status = int(_ntdll.NtSuspendProcess(handle))
        if status < 0:
            raise _status_error(self.pid, "暂停进程", status)

    def resume(self) -> None:
        handle = self._ensure_handle()
        status = int(_ntdll.NtResumeProcess(handle))
        if status < 0:
            raise _status_error(self.pid, "恢复进程", status)

    def is_running(self) -> bool:
        """True while the process is alive; False after it has exited."""
        if os.name != "nt":
            return False
        handle = self._handle
        if handle is None:
            # The wrapper normally has a handle because the guard only stores
            # processes after suspending them.  For standalone callers, probe
            # the PID without retaining a handle just for a liveness check.
            probe = _kernel32.OpenProcess(SYNCHRONIZE, False, self.pid)
            if not probe:
                code = _last_error("OpenProcess")
                if code == ERROR_INVALID_PARAMETER:
                    return False
                if code == ERROR_ACCESS_DENIED:
                    return True  # exists but cannot be queried; do not claim it exited
                raise _open_error(self.pid, "检查进程", code)
            try:
                result = int(_kernel32.WaitForSingleObject(probe, 0))
                return result == WAIT_TIMEOUT
            finally:
                _kernel32.CloseHandle(probe)
        result = int(_kernel32.WaitForSingleObject(handle, 0))
        if result == WAIT_TIMEOUT:
            return True
        if result == WAIT_OBJECT_0:
            return False
        raise _open_error(self.pid, "检查进程", _last_error("WaitForSingleObject"))

    def close(self) -> None:
        handle, self._handle = self._handle, None
        if handle is not None and os.name == "nt":
            _kernel32.CloseHandle(handle)

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass

    def __repr__(self) -> str:
        return f"WindowsProcess(pid={self.pid}, name={self._name!r})"


def iter_processes(names: Iterable[str] | None = None) -> list[WindowsProcess]:
    """Return a snapshot of running processes, optionally filtered by name.

    ``names`` is case-insensitive and accepts names with or without ``.exe``.
    Raises ``OSError`` if Windows cannot provide the process snapshot.
    """
    if os.name != "nt":
        return []
    targets: set[str] | None = None
    if names is not None:
        targets = set()
        for raw in names:
            name = str(raw).strip().casefold()
            if not name:
                continue
            targets.add(name)
            targets.add(name if name.endswith(".exe") else name + ".exe")

    snapshot = _kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snapshot or int(snapshot) == _INVALID_HANDLE_VALUE:
        raise _open_error(0, "枚举进程", _last_error("CreateToolhelp32Snapshot"))
    out: list[WindowsProcess] = []
    try:
        entry = _PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
        ok = _kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        if not ok:
            code = _last_error("Process32FirstW")
            if code not in {ERROR_NO_MORE_FILES, 0}:
                raise _open_error(0, "枚举进程", code)
            return out
        while ok:
            name = entry.szExeFile
            if targets is None or name.casefold() in targets:
                out.append(WindowsProcess(int(entry.th32ProcessID), name))
            ok = _kernel32.Process32NextW(snapshot, ctypes.byref(entry))
            if not ok:
                code = _last_error("Process32NextW")
                if code not in {ERROR_NO_MORE_FILES, 0}:
                    raise _open_error(0, "枚举进程", code)
                break
    finally:
        _kernel32.CloseHandle(snapshot)
    return out


def process_ids_by_name(names: Iterable[str]) -> list[int]:
    """Return PIDs whose executable name matches any of ``names``."""
    return [proc.pid for proc in iter_processes(names)]


def find_processes(names: Iterable[str]) -> list[WindowsProcess]:
    """Return live process wrappers whose names match any of ``names``."""
    return iter_processes(names)
