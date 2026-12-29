"""Windows UI Automation + input automation for the TTLX practice client.

This is a Python port of the behaviours proven in the original PowerShell
helper: raw-view UIA tree walk, left-panel question grid, stabilised reading,
mouse clicks on live option coordinates, F2 traversal and write-diff mapping.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import os
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from .normalize import norm, option_body, valid_choice
from .winproc import process_ids_by_name


class AutomationError(RuntimeError):
    pass


class AnswerError(AutomationError):
    pass


class ReviewPageError(AutomationError):
    """The client is on a read-only review page, not an active exam page."""


class CancelledError(RuntimeError):
    pass


if os.name == "nt":
    _user32 = ctypes.WinDLL("user32", use_last_error=True)

    class _POINT(ctypes.Structure):
        _fields_ = [("x", wt.LONG), ("y", wt.LONG)]

    class _RECT(ctypes.Structure):
        _fields_ = [("left", wt.LONG), ("top", wt.LONG), ("right", wt.LONG), ("bottom", wt.LONG)]

    _user32.GetForegroundWindow.restype = wt.HWND
    _user32.IsIconic.argtypes = [wt.HWND]
    _user32.IsIconic.restype = wt.BOOL
    _user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
    _user32.ShowWindow.restype = wt.BOOL
    _user32.SetForegroundWindow.argtypes = [wt.HWND]
    _user32.SetForegroundWindow.restype = wt.BOOL
    _user32.BringWindowToTop.argtypes = [wt.HWND]
    _user32.BringWindowToTop.restype = wt.BOOL
    _user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
    _user32.SetCursorPos.restype = wt.BOOL
    _user32.GetCursorPos.argtypes = [ctypes.POINTER(_POINT)]
    _user32.GetCursorPos.restype = wt.BOOL
    _user32.mouse_event.argtypes = [wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD, ctypes.c_size_t]
    _user32.mouse_event.restype = None
    _user32.keybd_event.argtypes = [wt.BYTE, wt.BYTE, wt.DWORD, ctypes.c_size_t]
    _user32.keybd_event.restype = None
    _user32.IsWindowVisible.argtypes = [wt.HWND]
    _user32.IsWindowVisible.restype = wt.BOOL
    _user32.GetWindowTextLengthW.argtypes = [wt.HWND]
    _user32.GetWindowTextLengthW.restype = ctypes.c_int
    _user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
    _user32.GetWindowTextW.restype = ctypes.c_int
    _user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
    _user32.GetWindowThreadProcessId.restype = wt.DWORD
    _user32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(_RECT)]
    _user32.GetWindowRect.restype = wt.BOOL
    _user32.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
    _user32.GetClassNameW.restype = ctypes.c_int
    _user32.SendMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
    _user32.SendMessageW.restype = ctypes.c_ssize_t
    _user32.EnumChildWindows.argtypes = [wt.HWND, ctypes.c_void_p, wt.LPARAM]
    _user32.EnumChildWindows.restype = wt.BOOL
    _ENUM_CHILD_PROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)
    _user32.AttachThreadInput.argtypes = [wt.DWORD, wt.DWORD, wt.BOOL]
    _user32.AttachThreadInput.restype = wt.BOOL
    _user32.GetWindowThreadProcessId.restype = wt.DWORD
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel32.GetCurrentThreadId.restype = wt.DWORD


VK_F2 = 0x71
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004

# UIA names emitted by the WinForms scroll bars inside the TTLX question view.
# They sit above the first option and used to win the old "lowest node" stem
# heuristic, producing "垂直滚动条" as every question's stem.
_SCROLL_CHROME_NAMES = {
    "垂直滚动条", "水平滚动条", "上下滚动条", "左右滚动条",
    "上一行", "下一行", "向上翻页", "向下翻页", "向左翻页", "向右翻页",
    "位置", "vertical scroll bar", "horizontal scroll bar",
    "line up", "line down", "page up", "page down",
    "page left", "page right", "thumb",
}
# UIA control type ids that are chrome/interactive widgets, never question text.
_NON_STEM_CONTROL_TYPES = {
    50000,  # Button
    50002,  # CheckBox
    50010,  # MenuBar
    50011,  # MenuItem
    50013,  # RadioButton
    50014,  # ScrollBar
    50015,  # Slider
    50018,  # Tab
    50019,  # TabItem
    50021,  # ToolBar
    50022,  # ToolTip
    50027,  # Thumb
    50037,  # TitleBar
    50038,  # Separator
    50040,  # AppBar
}
# Controls whose visible text lives in UIA ValuePattern rather than Name.
_VALUE_TEXT_CONTROL_TYPES = {
    50004,  # Edit (TTLX's RichEdit20W txtQuestion is exposed as this)
    50030,  # Document
}
# Default WinForms designer names leak into UIA Name but are never content.
_WINFORMS_CONTAINER_NAME = re.compile(
    r"^(?:ui)?(?:panel|flowlayoutpanel|tablelayoutpanel|splitcontainer|picturebox|groupbox|toolstrip|richtextbox|textbox|label)\d+$",
    re.IGNORECASE,
)

# The client has several read-only pages that can still contain a numbered
# question tree and A-D option text (notably 错题本 and 试题解析).  They must
# never be treated as an active exam: scanning them would feed review text to
# the solver, and clicking their "options" would be meaningless.  Keep these
# markers tied to UI chrome/titles, never to question stems or option text.
_REVIEW_PAGE_MARKERS = (
    "错题本", "错题训练", "查看错题", "试题解析", "答案和解析",
    "查看答案", "错误反馈",
)
_REVIEW_WINDOW_MARKERS = (
    "错题", "试题解析", "答案和解析", "答题结果", "练习报告", "考试成绩", "考试结果",
)
_REVIEW_AUTOMATION_IDS = {
    "btnShowAnswer", "btnErrorBack", "btnPratice", "btnDetail",
    "btnExerAgain", "btnViewResult", "rtxtContent",
}
REVIEW_PAGE_MESSAGE = (
    "检测到当前是错题本 / 试题解析等查看页面，不是正在作答的选择题页面。"
    "已停止扫描和作答，不会点击选项或写入题库。请返回正在作答的题目页后重试。"
)


def _dpi_aware() -> None:
    if os.name != "nt":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            _user32.SetProcessDPIAware()
        except Exception:
            pass


_dpi_aware()


class TTLXClient:
    def __init__(self, config: dict[str, Any] | None = None):
        self.config = dict(config or {})
        self.process_name = str(self.config.get("process_name") or "TTStuentExam")
        self.install_dir = Path(self.config.get("install_dir") or r"C:\Program Files (x86)\湖北省技能高考天天乐学学生端")
        self.answer_root = Path(self.config.get("answer_root") or r"C:\ProgramData\TTLXData\Exercise")
        self.left_panel_width = int(self.config.get("left_panel_width") or 377)
        self.choice_area_max_y = int(self.config.get("choice_area_max_y") or 400)
        self._uia = None
        self._UIA = None

    # ------------------------------------------------------------------ process / window
    def _process_ids(self) -> list[int]:
        return process_ids_by_name([self.process_name])

    def find_window(self) -> dict[str, Any]:
        pids = set(self._process_ids())
        if not pids:
            return {"running": False, "hwnd": 0, "pid": 0, "title": "", "process": self.process_name}
        best: dict[str, Any] | None = None
        proc_type = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)

        def callback(hwnd: int, _lparam: int) -> bool:
            nonlocal best
            try:
                pid = wt.DWORD()
                _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                if pid.value not in pids:
                    return True
                if not _user32.IsWindowVisible(hwnd):
                    return True
                length = _user32.GetWindowTextLengthW(hwnd)
                if length <= 0:
                    return True
                buf = ctypes.create_unicode_buffer(length + 1)
                _user32.GetWindowTextW(hwnd, buf, length + 1)
                rect = _RECT()
                _user32.GetWindowRect(hwnd, ctypes.byref(rect))
                area = max(0, rect.right - rect.left) * max(0, rect.bottom - rect.top)
                candidate = {"running": True, "hwnd": int(hwnd), "pid": int(pid.value), "title": buf.value, "area": area}
                if best is None or area > best.get("area", 0):
                    best = candidate
            except Exception:
                pass
            return True

        try:
            _user32.EnumWindows(proc_type(callback), 0)
        except Exception:
            pass
        if best:
            best.pop("area", None)
            best["process"] = self.process_name
            return best
        return {"running": True, "hwnd": 0, "pid": next(iter(pids)), "title": "", "process": self.process_name}

    def require_window(self) -> dict[str, Any]:
        info = self.find_window()
        if not info.get("hwnd"):
            if info.get("running"):
                raise AutomationError("检测到 TTLX 进程，但没有找到可见的主窗口（可能仍在启动或已最小化到托盘）")
            raise AutomationError("TTStuentExam 未运行，请先打开天天乐学学生端并进入选择题练习")
        return info

    def _window_title(self, hwnd: int) -> str:
        """Read the top-level window title cheaply (used to spot review forms)."""
        if os.name != "nt":
            return ""
        try:
            length = int(_user32.GetWindowTextLengthW(int(hwnd)))
            if length <= 0:
                return ""
            buf = ctypes.create_unicode_buffer(length + 1)
            _user32.GetWindowTextW(int(hwnd), buf, length + 1)
            return buf.value.strip()
        except Exception:
            return ""

    def _is_review_page(self, state: dict[str, Any], title: str | None = None) -> bool:
        """True for read-only wrong-question / answer-analysis pages.

        Markers are checked only in window titles and non-text-edit chrome
        nodes.  A legitimate question stem or option that happens to mention
        "错题本" must not trigger this guard.
        """
        window_title = str(title if title is not None else "").strip()
        if any(marker in window_title for marker in _REVIEW_WINDOW_MARKERS):
            return True
        stem_key = norm(state.get("stem"))
        option_keys = {norm(item) for item in (state.get("options") or []) if str(item).strip()}
        for node in state.get("_nodes") or []:
            automation_id = str(node.get("automation_id") or "")
            if automation_id in _REVIEW_AUTOMATION_IDS:
                return True
            if node.get("control_type") in _VALUE_TEXT_CONTROL_TYPES:
                continue
            if norm(node.get("name")) in option_keys or (stem_key and norm(node.get("name")) == stem_key):
                continue
            name = re.sub(r"\s+", "", str(node.get("name") or ""))
            if name and any(marker in name for marker in _REVIEW_PAGE_MARKERS):
                return True
        return False

    def _annotate_state(self, state: dict[str, Any], hwnd: int) -> dict[str, Any]:
        title = self._window_title(hwnd)
        state["window_title"] = title
        state["review_page"] = self._is_review_page(state, title)
        return state

    def activate(self, hwnd: int | None = None) -> bool:
        if hwnd is None:
            info = self.find_window()
            hwnd = info.get("hwnd") or 0
        if not hwnd:
            return False
        if _user32.IsIconic(hwnd):
            _user32.ShowWindow(hwnd, 9)  # SW_RESTORE
            time.sleep(0.35)
        if int(_user32.GetForegroundWindow() or 0) == int(hwnd):
            return True
        # A brief Alt tap releases the foreground lock in most cases.
        _user32.keybd_event(0x12, 0, 0, 0)
        _user32.keybd_event(0x12, 0, 2, 0)
        _user32.BringWindowToTop(hwnd)
        _user32.SetForegroundWindow(hwnd)
        time.sleep(0.25)
        if int(_user32.GetForegroundWindow() or 0) == int(hwnd):
            return True
        # Attach to the current foreground thread as a last resort.
        try:
            fg = _user32.GetForegroundWindow()
            tid_fg = _user32.GetWindowThreadProcessId(fg, None)
            tid_me = _kernel32.GetCurrentThreadId()
            tid_target = _user32.GetWindowThreadProcessId(hwnd, None)
            _user32.AttachThreadInput(tid_me, tid_fg, True)
            _user32.AttachThreadInput(tid_me, tid_target, True)
            _user32.SetForegroundWindow(hwnd)
            time.sleep(0.2)
            _user32.AttachThreadInput(tid_me, tid_fg, False)
            _user32.AttachThreadInput(tid_me, tid_target, False)
        except Exception:
            pass
        return int(_user32.GetForegroundWindow() or 0) == int(hwnd)

    # ------------------------------------------------------------------ raw input
    def click_at(self, x: int, y: int) -> None:
        saved = _POINT()
        _user32.GetCursorPos(ctypes.byref(saved))
        _user32.SetCursorPos(int(x), int(y))
        time.sleep(0.06)
        _user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        time.sleep(0.05)
        _user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        time.sleep(0.05)
        _user32.SetCursorPos(saved.x, saved.y)

    def press_key(self, vk: int = VK_F2) -> None:
        _user32.keybd_event(vk, 0, 0, 0)
        time.sleep(0.04)
        _user32.keybd_event(vk, 0, 2, 0)

    # ------------------------------------------------------------------ UIA
    def _ensure_uia(self):
        if self._uia is not None:
            return self._uia
        import comtypes
        import comtypes.client

        try:
            comtypes.CoInitializeEx(0x2)  # COINIT_APARTMENTTHREADED
        except Exception:
            pass
        try:
            comtypes.client.GetModule("UIAutomationCore.dll")
            import comtypes.gen.UIAutomationClient as UIA

            self._UIA = UIA
            self._uia = comtypes.client.CreateObject(UIA.CUIAutomation, interface=UIA.IUIAutomation)
        except Exception as exc:
            raise AutomationError(f"初始化 Windows UI Automation 失败: {exc}") from exc
        return self._uia

    def _native_snapshot(self, hwnd: int) -> tuple[dict[str, int], list[dict[str, Any]]]:
        """Fast Win32 read of the real TTLX question view.

        Enumerating child HWNDs and reading their text with WM_GETTEXT takes
        only a few milliseconds, versus hundreds of milliseconds for walking
        ~160 UIA nodes with cross-process property calls.  In this client the
        stem is a RichEdit control (its WM_GETTEXT is the real question), and
        options are BUTTON children named "A. ..." through "D. ...".
        """
        if os.name != "nt":
            return {"x": 0, "y": 0, "w": 0, "h": 0}, []
        rect = _RECT()
        if not _user32.GetWindowRect(int(hwnd), ctypes.byref(rect)):
            return {"x": 0, "y": 0, "w": 0, "h": 0}, []
        root_rect = {
            "x": int(rect.left), "y": int(rect.top),
            "w": int(rect.right - rect.left), "h": int(rect.bottom - rect.top),
        }
        nodes: list[dict[str, Any]] = []

        def read_text(child_hwnd: int) -> str:
            try:
                length = int(_user32.SendMessageW(child_hwnd, 0x000E, 0, 0))  # WM_GETTEXTLENGTH
                if length <= 0:
                    return ""
                length = min(length, 65536)
                buf = ctypes.create_unicode_buffer(length + 2)
                _user32.SendMessageW(child_hwnd, 0x000D, length + 1, ctypes.cast(buf, ctypes.c_void_p).value)  # WM_GETTEXT
                return buf.value.replace("\r\n", "\n").replace("\r", "\n").strip()
            except Exception:
                return ""

        def collect(child_hwnd: int, _lparam: int) -> bool:
            try:
                if not _user32.IsWindowVisible(child_hwnd):
                    return True
                r = _RECT()
                if not _user32.GetWindowRect(child_hwnd, ctypes.byref(r)):
                    return True
                w, h = int(r.right - r.left), int(r.bottom - r.top)
                if w <= 0 or h <= 0:
                    return True
                cls_buf = ctypes.create_unicode_buffer(256)
                _user32.GetClassNameW(child_hwnd, cls_buf, 256)
                cls = cls_buf.value.casefold()
                text = read_text(child_hwnd)
                if not text:
                    return True
                if "richedit" in cls or cls == "edit" or cls.endswith(".edit"):
                    control_type = 50004  # Edit: txtQuestion stem
                elif "button" in cls:
                    control_type = 50013 if re.match(r"^[A-DＡ-Ｄ][.．、:：]", text) else 50000
                elif "static" in cls:
                    control_type = 50020  # Text
                else:
                    control_type = 50033  # Pane / window
                nodes.append({
                    "name": text, "x": int(r.left), "y": int(r.top), "w": w, "h": h,
                    "control_type": control_type, "automation_id": "", "native_win32": True,
                })
            except Exception:
                pass
            return True

        try:
            _user32.EnumChildWindows(int(hwnd), ctypes.cast(_ENUM_CHILD_PROC(collect), ctypes.c_void_p), 0)
        except Exception:
            return root_rect, []
        return root_rect, nodes

    def _node_text(self, child: Any, control_type: int) -> str:
        """Return visible UIA text from Name, or from Value for unnamed edits.

        TTLX's question stem is a RichEdit whose Name is empty.  Its text is
        exposed only through ValuePattern, so named-node scraping misses it.
        """
        name = str(child.CurrentName or "").strip()
        if name:
            return name
        if control_type not in _VALUE_TEXT_CONTROL_TYPES:
            return ""
        try:
            value = child.GetCurrentPropertyValue(self._UIA.UIA_ValueValuePropertyId)
            if isinstance(value, str):
                return value.replace("\r\n", "\n").replace("\r", "\n").strip()
        except Exception:
            pass
        return ""

    def _collect_nodes(self, hwnd: int) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        uia = self._ensure_uia()
        try:
            root = uia.ElementFromHandle(int(hwnd))
            rr = root.CurrentBoundingRectangle
            root_rect = {"x": int(rr.left), "y": int(rr.top), "w": int(rr.right - rr.left), "h": int(rr.bottom - rr.top)}
            walker = uia.RawViewWalker
        except Exception as exc:
            raise AutomationError(f"无法读取 TTLX 窗口界面（窗口可能已关闭）: {exc}") from exc
        nodes: list[dict[str, Any]] = []
        stack: list[tuple[Any, int]] = [(root, 0)]
        seen: set[tuple] = set()
        while stack:
            parent, depth = stack.pop()
            children_to_visit: list[tuple[Any, int]] = []
            try:
                child = walker.GetFirstChildElement(parent)
            except Exception:
                continue
            while child is not None:
                try:
                    offscreen = bool(child.CurrentIsOffscreen)
                    r = child.CurrentBoundingRectangle
                    w = int(r.right - r.left)
                    h = int(r.bottom - r.top)
                    if not offscreen and w > 0 and h > 0:
                        try:
                            control_type = int(child.CurrentControlType)
                        except Exception:
                            control_type = 0
                        name = self._node_text(child, control_type)
                        if name.strip():
                            try:
                                automation_id = str(child.CurrentAutomationId or "")
                            except Exception:
                                automation_id = ""
                            rec = {
                                "name": name.strip(), "x": int(r.left), "y": int(r.top), "w": w, "h": h,
                                "control_type": control_type, "automation_id": automation_id,
                            }
                            sig = (rec["name"], rec["x"], rec["y"], rec["w"], rec["h"], control_type)
                            if sig not in seen:
                                seen.add(sig)
                                nodes.append(rec)
                    if depth < 16:
                        children_to_visit.append((child, depth + 1))
                except Exception:
                    pass
                try:
                    child = walker.GetNextSiblingElement(child)
                except Exception:
                    break
            # The raw-view walker yields siblings in screen/tree order (the
            # active TTLX question panel is first).  A plain LIFO push of
            # siblings would reverse that order; push in reverse so the first
            # child's subtree is visited first, matching the real UI order.
            for item in reversed(children_to_visit):
                stack.append(item)
        return root_rect, nodes

    def _parse_state(self, root_rect: dict[str, int], nodes: list[dict[str, Any]]) -> dict[str, Any]:
        edge = root_rect["x"] + self.left_panel_width
        ops = [
            n for n in nodes
            if re.match(r"^[A-D][.\uFF0E\u3001]", n["name"]) and n["x"] >= edge and n["w"] > 20
        ]
        ops.sort(key=lambda n: (n["y"], n["x"]))
        stem = ""
        if ops:
            top = ops[0]["y"]
            # The live TTLX question view identifies its stem control as
            # txtQuestion.  Prefer that explicit, value-bearing edit control
            # when present; the geometry heuristic remains as a generic
            # fallback for other client layouts.
            explicit = next((
                n for n in nodes
                if (
                    n.get("automation_id") == "txtQuestion"
                    or (n.get("native_win32") and n.get("control_type") == 50004)
                )
                and n["x"] >= edge and n["y"] < top and n["w"] > 20
                and str(n.get("name") or "").strip()
            ), None)
            if explicit is not None:
                stem = str(explicit["name"]).strip()
            cand: list[dict[str, Any]] = []
            if not stem:
                for n in nodes:
                    name = str(n.get("name") or "").strip()
                    compact = re.sub(r"\s+", "", name)
                    if n["x"] < edge or n["y"] >= top:
                        continue
                    if n["w"] < 72:  # scroll-bar thumbs, icon buttons and glyphs
                        continue
                    if n.get("control_type") in _NON_STEM_CONTROL_TYPES:
                        continue
                    if len(compact) <= 3 or compact.casefold() in _SCROLL_CHROME_NAMES:
                        continue
                    if _WINFORMS_CONTAINER_NAME.match(compact):
                        continue
                    if name.startswith("<<") or re.match(r"^[A-DＡ-Ｄ][.．、:：]\s*", name):
                        continue
                    cand.append(n)
                if cand:
                    # Among real text controls, the lowest wide block above the
                    # options is the stem. Tie on Y goes to the wider text block.
                    cand.sort(key=lambda n: (int(n["y"]), int(n["w"]), len(norm(n.get("name")))))
                    stem = str(cand[-1]["name"]).strip()
        return {
            "stem": stem,
            "ops": ops,
            "options": [n["name"] for n in ops],
            "root": root_rect,
            "edge": edge,
            "nodes": len(nodes),
            "_nodes": nodes,
        }

    def read_state(self, hwnd: int | None = None) -> dict[str, Any]:
        """Read stem and live A-D options, preferring the fast native path.

        Falls back to the generic UIA raw-tree walker when a client/layout does
        not expose native child controls with text.
        """
        if hwnd is None:
            hwnd = self.require_window()["hwnd"]
        native_root, native_nodes = self._native_snapshot(hwnd)
        state = self._parse_state(native_root, native_nodes)
        self._annotate_state(state, hwnd)
        if state["stem"] and len(state["ops"]) >= 4:
            return state
        try:
            uia_root, uia_nodes = self._collect_nodes(hwnd)
            uia_state = self._parse_state(uia_root, uia_nodes)
            self._annotate_state(uia_state, hwnd)
        except Exception:
            if state["ops"] or state["stem"]:
                return state
            raise
        if (bool(uia_state["stem"]), len(uia_state["ops"]), uia_state["nodes"]) > (
            bool(state["stem"]), len(state["ops"]), state["nodes"]
        ):
            chosen = uia_state
        else:
            chosen = state
        # Either snapshot may expose the review-page marker (for example a
        # UIA-only button automation id); never lose it when choosing a state.
        chosen["review_page"] = bool(state.get("review_page") or uia_state.get("review_page"))
        return chosen

    def _find_cells(
        self,
        hwnd: int,
        number: int,
        root_x: int | None = None,
        *,
        nodes: list[dict[str, Any]] | None = None,
    ) -> list[dict[str, Any]]:
        if root_x is None or nodes is None:
            rr, collected = self._collect_nodes(hwnd)
            if nodes is None:
                nodes = collected
            if root_x is None:
                root_x = rr["x"]
        edge = root_x + self.left_panel_width
        cells = [
            n for n in nodes
            if n["name"] == str(number) and 26 <= n["w"] <= 34 and 26 <= n["h"] <= 34
            and n["x"] < edge and n["y"] < self.choice_area_max_y
        ]
        cells.sort(key=lambda n: (n["y"], n["x"]))
        return cells

    @staticmethod
    def _state_key(st: dict[str, Any]) -> str:
        """Signature used to tell whether a key/click actually changed the question."""
        return str(st.get("stem") or "") + "||" + "||".join(str(x) for x in (st.get("options") or []))

    def _settle_changed(
        self,
        hwnd: int,
        previous_key: str | None,
        *,
        poll_ms: int,
        stable_reads: int,
        min_settle_ms: int,
        max_wait_ms: int,
        cancel_event: Any = None,
    ) -> tuple[dict[str, Any] | None, str]:
        """Wait for a different, stable UIA state after F2/a corrective click.

        Returns ``(state, "ready" | "unsettled" | "not_ready" | "unchanged")``.
        A stable different state without A-D options means F2 crossed the end
        of the choice section; we stop there rather than pressing keys blindly.
        """
        started = time.monotonic()
        deadline = started + max(1, max_wait_ms) / 1000.0
        last_key = ""
        same = 0
        last_st: dict[str, Any] | None = None
        while time.monotonic() < deadline:
            if cancel_event is not None and cancel_event.is_set():
                raise CancelledError("扫描已取消")
            time.sleep(max(1, poll_ms) / 1000.0)
            cur = self.read_state(hwnd)
            if cur.get("review_page"):
                raise ReviewPageError(REVIEW_PAGE_MESSAGE)
            key = self._state_key(cur)
            if previous_key is not None and key == previous_key:
                continue
            last_st = cur
            if key == last_key:
                same += 1
            else:
                last_key = key
                same = 1
            ready = len(cur["ops"]) >= 4 and bool(str(cur["stem"]).strip())
            needed = stable_reads if ready else max(3, stable_reads + 1)
            if same >= needed and (time.monotonic() - started) * 1000 >= min_settle_ms:
                return cur, ("ready" if ready else "not_ready")
        if last_st is not None:
            ready = len(last_st["ops"]) >= 4 and bool(str(last_st["stem"]).strip())
            if ready:
                return last_st, "unsettled"
            return last_st, "not_ready"
        return None, "unchanged"

    def settle(
        self,
        hwnd: int,
        *,
        poll_ms: int | None = None,
        stable_reads: int | None = None,
        min_settle_ms: int | None = None,
        max_wait_ms: int | None = None,
    ) -> dict[str, Any]:
        poll = int(poll_ms if poll_ms is not None else self.config.get("poll_ms", 180))
        reads = int(stable_reads if stable_reads is not None else self.config.get("stable_reads", 3))
        min_ms = int(min_settle_ms if min_settle_ms is not None else self.config.get("min_settle_ms", 850))
        max_ms = int(max_wait_ms if max_wait_ms is not None else self.config.get("max_wait_ms", 5000))
        started = time.perf_counter()
        last_key = ""
        same = 0
        st: dict[str, Any] | None = None
        settled = False
        while (time.perf_counter() - started) * 1000 < max_ms:
            time.sleep(poll / 1000.0)
            cur = self.read_state(hwnd)
            if cur.get("review_page"):
                raise ReviewPageError(REVIEW_PAGE_MESSAGE)
            if len(cur["options"]) < 4:
                continue
            key = cur["stem"] + "||" + "||".join(cur["options"])
            if key == last_key:
                same += 1
            else:
                same = 1
                last_key = key
            st = cur
            if same >= reads and (time.perf_counter() - started) * 1000 >= min_ms:
                settled = True
                break
        if st is None:
            st = self.read_state(hwnd)
        st = dict(st)
        st["settled"] = settled and len(st.get("options", [])) >= 4
        return st

    # ------------------------------------------------------------------ filesystem
    def _answer_root_candidates(self) -> list[tuple[Path, str]]:
        """Places where supported TTLX clients persist answer records.

        Older clients put answer files directly under
        ``C:\\ProgramData\\TTLXData\\Exercise``.  Newer TTLXStudentClient
        installs use ``C:\\TTLX\\TTLXExam\\<student-guid>\\<paper-code>`` or
        ``C:\\TTLX\\TTLXExercise\\<student-guid>\\<date>\\<paper-code>``.
        """
        out: list[tuple[Path, str]] = []
        seen: set[str] = set()

        def add(path: Path, kind: str) -> None:
            key = str(path).casefold()
            if key not in seen:
                seen.add(key)
                out.append((path, kind))

        add(Path(self.answer_root), "auto")
        drive = os.environ.get("SystemDrive") or "C:"
        new_base = Path(drive + "\\TTLX")
        add(new_base / "TTLXExam", "nested")
        add(new_base / "TTLXExercise", "nested")
        add(new_base / "TTLXWrongTrain", "nested")
        add(Path(drive + "\\TTLXExercise"), "nested")
        return out

    def _iter_paper_dirs(self, root: Path, kind: str) -> list[Path]:
        """Enumerate paper folders for old flat and new nested client layouts."""
        if not root.is_dir():
            return []
        if kind in {"auto", "flat"}:
            try:
                direct = [d for d in root.iterdir() if d.is_dir()]
            except OSError:
                direct = []
            if direct:
                return direct
        if kind in {"auto", "nested"}:
            # Paper codes look like ``4948-7270`` / ``QQ1400-5487``.
            # Never descend into operation-question asset folders.
            found: list[Path] = []
            try:
                for d in root.rglob("*"):
                    if not d.is_dir():
                        continue
                    try:
                        rel = d.relative_to(root)
                    except ValueError:
                        continue
                    if len(rel.parts) <= 4 and re.match(r"^[A-Za-z]*\d+(?:-\d+)+$", d.name):
                        found.append(d)
            except OSError:
                pass
            return found
        return []

    def list_paper_dirs(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        seen: set[str] = set()
        for root, kind in self._answer_root_candidates():
            for d in self._iter_paper_dirs(root, kind):
                key = str(d).casefold()
                if key in seen:
                    continue
                seen.add(key)
                try:
                    st = d.stat()
                    try:
                        files = sum(1 for f in d.iterdir() if f.is_file())
                    except OSError:
                        files = 0
                    out.append({
                        "name": d.name, "path": str(d), "mtime": st.st_mtime,
                        "mtime_text": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
                        "files": files, "root": str(root),
                    })
                except OSError:
                    continue
        out.sort(key=lambda x: x["mtime"], reverse=True)
        return out

    def latest_paper_dir(self) -> Path:
        dirs = self.list_paper_dirs()
        if not dirs:
            checked = ", ".join(str(root) for root, _kind in self._answer_root_candidates() if root.is_dir())
            raise AutomationError(f"没有找到答题落盘目录（已检查 {checked or self.answer_root}）。请先在客户端中打开一份练习卷")
        return Path(dirs[0]["path"])

    @staticmethod
    def snapshot(directory: Path) -> dict[str, tuple[int, int]]:
        snap: dict[str, tuple[int, int]] = {}
        try:
            for f in directory.iterdir():
                if f.is_file():
                    try:
                        st = f.stat()
                        snap[f.name] = (st.st_mtime_ns, st.st_size)
                    except OSError:
                        continue
        except OSError:
            pass
        return snap

    @staticmethod
    def diff_before(directory: Path, before: dict[str, tuple[int, int]]) -> list[str]:
        now = TTLXClient.snapshot(directory)
        return [k for k, v in now.items() if before.get(k) != v]

    # ------------------------------------------------------------------ status
    def status(self) -> dict[str, Any]:
        info = self.find_window()
        dirs = self.list_paper_dirs()
        active_root = dirs[0].get("root") if dirs else str(self.answer_root)
        return {
            "process": self.process_name,
            "running": bool(info.get("running")),
            "hwnd": int(info.get("hwnd") or 0),
            "pid": int(info.get("pid") or 0),
            "title": info.get("title") or "",
            "installed": self.install_dir.is_dir(),
            "install_dir": str(self.install_dir),
            "model_dll": (self.install_dir / "TTLX.Model.dll").is_file(),
            "answer_root": str(active_root),
            "answer_root_exists": bool(dirs) or self.answer_root.is_dir(),
            "paper_dirs": dirs[:20],
            "latest_paper": dirs[0] if dirs else None,
        }

    # ------------------------------------------------------------------ scan
    def scan(
        self,
        total: int = 70,
        *,
        progress_cb: Callable[[dict[str, Any]], None] | None = None,
        cancel_event: Any = None,
    ) -> list[dict[str, Any]]:
        """Read choice questions sequentially with keyboard F2 traversal.

        Mouse input is used once to anchor question 1.  Every following
        question is reached by F2, and we wait for a *different*, stable UIA
        state before recording it.  A numbered-cell click is only a fallback
        when F2 produces no change at all.
        """
        results: list[dict[str, Any]] = []
        total = int(total)
        if total <= 0:
            return results
        cfg = self.config
        poll_ms = max(1, int(cfg.get("scan_poll_ms", 60)))
        stable_reads = max(1, int(cfg.get("scan_stable_reads", 2)))
        min_settle_ms = max(0, int(cfg.get("scan_min_settle_ms", 160)))
        max_wait_ms = max(1, int(cfg.get("scan_max_wait_ms", 3000)))
        anchor_wait_ms = max(0, int(cfg.get("scan_anchor_wait_ms", 300)))
        hwnd = self.require_window()["hwnd"]

        def record_status(q: int, status: str) -> None:
            results.append({"q": q, "text": status, "options": [], "settled": False})
            if progress_cb:
                progress_cb({"q": q, "total": total, "status": status, "text": "", "options_count": 0})

        def record_ready(q: int, st: dict[str, Any]) -> None:
            results.append({"q": q, "text": st["stem"], "options": list(st["options"]), "settled": True})
            if progress_cb:
                flat = re.sub(r"\s+", " ", st["stem"]).strip()
                progress_cb({
                    "q": q, "total": total, "status": "OK", "text": flat[:120],
                    "options_count": len(st["options"]), "options": st["options"],
                })

        def fill(start: int, status: str) -> None:
            for qq in range(start, total + 1):
                record_status(qq, status)

        if cancel_event is not None and cancel_event.is_set():
            raise CancelledError("扫描已取消")
        if not self.activate(hwnd):
            fill(1, "NO_FOCUS")
            return results
        initial = self.read_state(hwnd)
        if initial.get("review_page"):
            raise ReviewPageError(REVIEW_PAGE_MESSAGE)
        cells = self._find_cells(hwnd, 1, root_x=initial["root"]["x"], nodes=initial.get("_nodes"))
        if not cells:
            fill(1, "NUMBER_NOT_FOUND")
            return results

        # Anchor once with a real click on cell 1; afterwards never click the
        # question grid during a normal F2 scan.
        cell = cells[0]
        self.click_at(cell["x"] + cell["w"] // 2, cell["y"] + cell["h"] // 2)
        if anchor_wait_ms:
            time.sleep(anchor_wait_ms / 1000.0)
        st, kind = self._settle_changed(
            hwnd, None, poll_ms=poll_ms, stable_reads=stable_reads,
            min_settle_ms=min_settle_ms, max_wait_ms=max_wait_ms, cancel_event=cancel_event,
        )
        if kind != "ready" or st is None:
            if kind == "unsettled":
                status = "UNSETTLED"
            else:
                status = "NOT_CHOICE" if st is None or len(st["ops"]) < 4 else "STEM_NOT_FOUND"
            record_status(1, status)
            fill(2, "NUMBER_NOT_FOUND")
            return results
        record_ready(1, st)
        previous_key = self._state_key(st)
        previous_st = st

        for q in range(2, total + 1):
            if cancel_event is not None and cancel_event.is_set():
                raise CancelledError("扫描已取消")
            if not self.activate(hwnd):
                record_status(q, "NO_FOCUS")
                fill(q + 1, "NO_FOCUS")
                break
            self.press_key(VK_F2)
            st, kind = self._settle_changed(
                hwnd, previous_key, poll_ms=poll_ms, stable_reads=stable_reads,
                min_settle_ms=min_settle_ms, max_wait_ms=max_wait_ms, cancel_event=cancel_event,
            )
            if kind == "ready" and st is not None:
                record_ready(q, st)
                previous_st = st
                previous_key = self._state_key(st)
                continue
            if kind == "unsettled":
                record_status(q, "UNSETTLED")
                fill(q + 1, "NUMBER_NOT_FOUND")
                break
            if kind == "not_ready":
                status = "NOT_CHOICE" if st is None or len(st["ops"]) < 4 else "STEM_NOT_FOUND"
                record_status(q, status)
                fill(q + 1, "NUMBER_NOT_FOUND")
                break

            # F2 was ignored or the UIA signature did not change within the
            # timeout.  Only then check whether cell q still exists and use a
            # single corrective mouse click as a fallback.
            cells = self._find_cells(hwnd, q, root_x=previous_st["root"]["x"], nodes=previous_st.get("_nodes"))
            if not cells:
                record_status(q, "NUMBER_NOT_FOUND")
                fill(q + 1, "NUMBER_NOT_FOUND")
                break
            cell = cells[0]
            self.click_at(cell["x"] + cell["w"] // 2, cell["y"] + cell["h"] // 2)
            st, fallback_kind = self._settle_changed(
                hwnd, previous_key, poll_ms=poll_ms, stable_reads=stable_reads,
                min_settle_ms=min_settle_ms, max_wait_ms=max_wait_ms, cancel_event=cancel_event,
            )
            if fallback_kind == "ready" and st is not None:
                record_ready(q, st)
                previous_st = st
                previous_key = self._state_key(st)
                continue
            if fallback_kind == "unsettled":
                record_status(q, "UNSETTLED")
            elif st is not None and len(st["ops"]) >= 4 and not st.get("stem"):
                record_status(q, "STEM_NOT_FOUND")
            elif fallback_kind == "not_ready":
                record_status(q, "NOT_CHOICE")
            else:
                record_status(q, "NO_CHANGE")
            fill(q + 1, "NUMBER_NOT_FOUND")
            break
        return results

    # ------------------------------------------------------------------ answer
    def answer(
        self,
        scan: list[dict[str, Any]],
        answers: dict[str, str],
        *,
        paper_dir: str | Path | None = None,
        progress_cb: Callable[[dict[str, Any]], None] | None = None,
        cancel_event: Any = None,
        wait_ms: int | None = None,
        key_delay_ms: int | None = None,
        allow_partial: bool = False,
    ) -> dict[str, Any]:
        valid_items = [it for it in scan if valid_choice(it)]
        if not valid_items:
            raise AnswerError("扫描结果里没有可作答的选择题")
        mapping: dict[str, dict[str, Any]] = {}
        for it in valid_items:
            q = int(it["q"])
            letter = str(answers.get(str(q)) or "").strip().upper()
            if len(letter) != 1 or not ("A" <= letter <= "Z"):
                continue
            idx = ord(letter) - 65
            opts = list(it.get("options") or [])
            if idx < 0 or idx >= len(opts):
                continue
            key = norm(it.get("text"))
            if not key:
                continue
            mapping[key] = {"q": q, "letter": letter, "pick": opts[idx], "stem": it.get("text")}
        if not mapping:
            raise AnswerError("题干映射为空，请检查 scan 与答案文件")
        if len(mapping) < len(valid_items) and not allow_partial:
            missing = [int(it["q"]) for it in valid_items if norm(it.get("text")) not in mapping]
            raise AnswerError(f"答案不完整：扫描到 {len(valid_items)} 道选择题，仅匹配到 {len(mapping)} 个有效答案，缺少题号 {missing[:20]}")
        # File tracking is useful for verification/mapping, but it must never
        # block clicking answers.  New TTLX clients may use another directory
        # layout (or no per-answer files at all); degrade to click-only mode
        # and say so instead of failing before the first click.
        target_error = ""
        target_dir: Path | None = None
        if paper_dir:
            candidate = Path(paper_dir)
            if candidate.is_dir():
                target_dir = candidate
            else:
                target_error = f"落盘目录不存在: {candidate}"
        else:
            try:
                target_dir = self.latest_paper_dir()
            except AutomationError as exc:
                target_error = str(exc)
        hwnd = self.require_window()["hwnd"]
        initial_state = self.read_state(hwnd)
        if initial_state.get("review_page"):
            raise ReviewPageError(REVIEW_PAGE_MESSAGE)
        wait = int(wait_ms if wait_ms is not None else self.config.get("wait_ms", 500))
        delay = int(key_delay_ms if key_delay_ms is not None else self.config.get("key_delay_ms", 320))
        first_key = norm(valid_items[0].get("text"))
        cells = self._find_cells(hwnd, 1)
        if not cells:
            raise AnswerError("找不到题号 1 的题号格，无法归位")
        cell = cells[0]
        self.click_at(cell["x"] + cell["w"] // 2, cell["y"] + cell["h"] // 2)
        time.sleep(0.9)
        st0 = self.read_state(hwnd)
        at_first = norm(st0["stem"]) == first_key
        if not at_first:
            cell = (self._find_cells(hwnd, 1) or [None])[0]
            if cell:
                self.click_at(cell["x"] + cell["w"] // 2, cell["y"] + cell["h"] // 2)
                time.sleep(0.9)
                st0 = self.read_state(hwnd)
                at_first = norm(st0["stem"]) == first_key
        if progress_cb:
            progress_cb({"phase": "answer", "event": "at_first", "ok": at_first, "paper_dir": str(target_dir) if target_dir else "", "head": re.sub(r"\s+", " ", st0["stem"])[:60]})
        if not at_first:
            raise AnswerError("点击题号 1 后未能归位到第 1 题，已中止作答以避免误点")

        entries: list[dict[str, Any]] = []
        handled: set[str] = set()
        seq = 0
        last_key = ""
        same_stem = 0
        cancelled = False
        limit = len(mapping) * 3 + 30
        for _ in range(limit):
            if cancel_event is not None and cancel_event.is_set():
                cancelled = True
                break
            if len(handled) >= len(mapping):
                break
            if not self.activate(hwnd):
                entries.append({"seq": 0, "status": "NO_FOCUS", "message": "窗口失去焦点，已中止"})
                break
            st = self.read_state(hwnd)
            if st.get("review_page"):
                raise ReviewPageError(REVIEW_PAGE_MESSAGE)
            if len(st["ops"]) < 4:
                entries.append({"seq": 0, "status": "NOT_CHOICE", "message": "当前不是选择题界面，已停止"})
                break
            key = norm(st["stem"])
            if key and key == last_key:
                same_stem += 1
            else:
                same_stem = 0
                last_key = key
            if same_stem >= 3:
                break
            if key not in mapping:
                entries.append({"seq": 0, "status": "UNKNOWN", "stem": st["stem"], "message": "题干不在答案映射中，已跳过"})
                if progress_cb:
                    progress_cb({"phase": "answer", "event": "unknown", "stem": re.sub(r"\s+", " ", st["stem"])[:80]})
                self.press_key(VK_F2)
                time.sleep(delay / 1000.0)
                continue
            if key in handled:
                self.press_key(VK_F2)
                time.sleep(delay / 1000.0)
                continue
            exp = mapping[key]
            target_body = norm(option_body(exp["pick"]))
            idx = -1
            for i, op in enumerate(st["ops"]):
                if norm(op["name"]) == norm(exp["pick"]) or norm(option_body(op["name"])) == target_body:
                    idx = i
                    break
            seq += 1
            if idx < 0:
                handled.add(key)
                entry = {
                    "seq": seq, "status": "OPTION_NOT_FOUND", "q": exp["q"], "letter": exp["letter"],
                    "pick": exp["pick"], "stem": st["stem"], "file": "", "changed": [], "no_write": True,
                }
                entries.append(entry)
                if progress_cb:
                    progress_cb({"phase": "answer", "event": "option_not_found", "seq": seq, "q": exp["q"], "letter": exp["letter"], "pick": exp["pick"]})
                if len(handled) < len(mapping):
                    self.press_key(VK_F2)
                    time.sleep(delay / 1000.0)
                continue
            before_snap = self.snapshot(target_dir) if target_dir is not None else None
            op = st["ops"][idx]
            self.click_at(op["x"] + op["w"] // 2, op["y"] + op["h"] // 2)
            time.sleep(wait / 1000.0)
            changed = self.diff_before(target_dir, before_snap) if target_dir is not None and before_snap is not None else []
            file = ""
            if changed:
                now_snap = self.snapshot(target_dir)
                changed.sort(key=lambda name: (now_snap.get(name, (0, 0))[0], name), reverse=True)
                file = changed[0]
            entry = {
                "seq": seq, "status": "CLICKED", "q": exp["q"], "letter": exp["letter"],
                "option": op["name"], "pick": exp["pick"], "stem": st["stem"],
                "file": file, "changed": changed, "no_write": not bool(file),
            }
            entries.append(entry)
            handled.add(key)
            if progress_cb:
                progress_cb({
                    "phase": "answer", "event": "clicked", "seq": seq, "q": exp["q"], "letter": exp["letter"],
                    "option": op["name"], "file": file, "no_write": not bool(file),
                    "handled": len(handled), "total": len(mapping),
                })
            if len(handled) < len(mapping):
                self.press_key(VK_F2)
                time.sleep(delay / 1000.0)
        return {
            "paper_dir": str(target_dir) if target_dir is not None else "",
            "tracking_available": target_dir is not None,
            "tracking_error": target_error,
            "entries": entries,
            "mapped": len(mapping),
            "handled": len(handled),
            "clicked": sum(1 for e in entries if e.get("status") == "CLICKED"),
            "no_write": sum(1 for e in entries if e.get("status") == "CLICKED" and e.get("no_write")),
            "failed": sum(1 for e in entries if e.get("status") in {"OPTION_NOT_FOUND", "UNKNOWN", "NO_FOCUS", "NOT_CHOICE"}),
            "cancelled": cancelled,
            "completed": len(handled) >= len(mapping),
        }
