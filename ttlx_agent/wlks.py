"""MySQL practice adapter for WLKS (K_CLIENT.EXE) and the TTLX client.

* Reads the current question from the running practice client via Win32
  rich-text controls (WLKS) or UI Automation (TTLX), without clicking or
  modifying the client.
* Parses the answer folder, database name and numbered tasks.
* Talks to the local practice MySQL instance and can run SQL for learning.
* Applies the worked db_bus guide on explicit confirmation, with file backups
  and read-back verification.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import hashlib
import json
import os
import re
import shutil
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from .winproc import iter_processes
from .wlks_guide import build_guide


class WlksError(RuntimeError):
    pass


WLKS_PROCESS = "K_CLIENT.EXE"
TTLX_PROCESS = "TTStuentExam"
_CLIENT_META: dict[str, dict[str, str]] = {
    "wlks": {"label": "WLKS · K_CLIENT", "source": "WLKS", "short": "WLKS K_CLIENT"},
    "ttlx": {"label": "TTLX · 学生端", "source": "TTLX", "short": "TTLX 学生端"},
}


# --------------------------------------------------------------------------- Win32 reading

if os.name == "nt":
    _u = ctypes.WinDLL("user32", use_last_error=True)
    _u.SendMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
    _u.SendMessageW.restype = ctypes.c_ssize_t
    _u.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
    _u.GetClassNameW.restype = ctypes.c_int
    _u.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
    _u.GetWindowTextW.restype = ctypes.c_int
    _u.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
    _u.GetWindowThreadProcessId.restype = wt.DWORD
    _u.IsWindowVisible.argtypes = [wt.HWND]
    _u.IsWindowVisible.restype = wt.BOOL
    _u.EnumWindows.argtypes = [ctypes.c_void_p, wt.LPARAM]
    _u.EnumChildWindows.argtypes = [wt.HWND, ctypes.c_void_p, wt.LPARAM]
    _ENUM_PROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)


def find_wlks_process() -> dict[str, Any] | None:
    for p in iter_processes([WLKS_PROCESS]):
        return {"pid": int(p.pid), "name": WLKS_PROCESS}
    return None


def _client_process_name(config: Any = None) -> str:
    """Resolve the configured TTLX executable name without forcing ``.exe``."""
    client: Any = None
    if isinstance(config, dict):
        client = config.get("client")
    else:
        client = getattr(config, "client", None)
    if isinstance(client, dict):
        name = str(client.get("process_name") or "").strip()
        if len(name) >= 4:
            return name
    return TTLX_PROCESS


def _ttlx_processes(process_name: str | None = None) -> list[dict[str, Any]]:
    name = str(process_name or TTLX_PROCESS).strip()
    out: list[dict[str, Any]] = []
    for p in iter_processes([name]):
        try:
            actual = str(p.name() or name)
        except Exception:
            actual = name
        out.append({"pid": int(p.pid), "name": actual, "kind": "ttlx", "label": _CLIENT_META["ttlx"]["label"]})
    return out


def find_ttlx_process(process_name: str | None = None) -> dict[str, Any] | None:
    processes = _ttlx_processes(process_name)
    if not processes:
        return None
    p = processes[0]
    return {"pid": p["pid"], "name": p["name"]}


def find_mysql_clients(config: Any = None) -> list[dict[str, Any]]:
    """Return supported practice clients that are currently running.

    TTLX is checked first because its MySQL exercise page is the newer
    client.  WLKS remains supported unchanged; if TTLX is merely sitting on a
    choice page, the reader below ignores it and falls through to WLKS.
    """
    out: list[dict[str, Any]] = []
    for p in _ttlx_processes(_client_process_name(config)):
        out.append(p)
    wlks = find_wlks_process()
    if wlks:
        out.append({
            "pid": wlks["pid"], "name": wlks["name"], "kind": "wlks",
            "label": _CLIENT_META["wlks"]["label"],
        })
    return out


def _pid_top_windows(pid: int) -> list[int]:
    out: list[int] = []

    def cb(hwnd: int, _lparam: int) -> bool:
        p = wt.DWORD()
        _u.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
        if int(p.value) == pid:
            out.append(int(hwnd))
        return True

    _u.EnumWindows(ctypes.cast(_ENUM_PROC(cb), ctypes.c_void_p), 0)
    return out


def _child_windows(hwnd: int) -> list[int]:
    out: list[int] = []

    def cb(ch: int, _lparam: int) -> bool:
        out.append(int(ch))
        return True

    _u.EnumChildWindows(hwnd, ctypes.cast(_ENUM_PROC(cb), ctypes.c_void_p), 0)
    return out


def _class_name(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    _u.GetClassNameW(hwnd, buf, 256)
    return buf.value


def _window_title(hwnd: int) -> str:
    n = 512
    buf = ctypes.create_unicode_buffer(n + 1)
    _u.GetWindowTextW(hwnd, buf, n)
    return buf.value


def _control_text(hwnd: int) -> str:
    try:
        n = int(_u.SendMessageW(hwnd, 0x000E, 0, 0))  # WM_GETTEXTLENGTH
        if n <= 0:
            return ""
        buf = ctypes.create_unicode_buffer(n + 2)
        _u.SendMessageW(hwnd, 0x000D, n + 1, ctypes.cast(buf, ctypes.c_void_p).value)  # WM_GETTEXT
        return buf.value
    except Exception:
        return ""


def _read_wlks_current_text(proc: dict[str, Any]) -> dict[str, Any]:
    """Read WLKS's rich-text MySQL question without clicking."""
    candidates: list[dict[str, Any]] = []
    for top in _pid_top_windows(int(proc["pid"])):
        top_title = _window_title(top)
        top_visible = bool(_u.IsWindowVisible(top))
        for ch in _child_windows(top):
            cls = _class_name(ch)
            if cls not in {"RichTextWndClass", "ThunderRT6TextBox", "Edit", "Static"}:
                continue
            txt = _control_text(ch)
            if len(txt) < 80:
                continue
            # Scoring / checking result windows also mention MySQL and database
            # names; never treat their output as the question text.
            if "【√】" in txt or "【×】" in txt or ("得分" in txt and "答题说明" not in txt):
                continue
            if not any(k in txt for k in ("答题说明", "MySQL", "答题", "试题", "数据库")):
                continue
            score = len(txt)
            if "答题说明" in txt:
                score += 10000
            if top_title.strip() == "答题":
                score += 5000
            if top_visible:
                score += 2000
            candidates.append({"score": score, "text": txt, "control_hwnd": ch, "window_hwnd": top, "window_title": top_title, "window_visible": top_visible})
    if not candidates:
        raise WlksError("K_CLIENT 正在运行，但没有读取到 MySQL 题目文本（请确认已进入答题界面）")
    best = max(candidates, key=lambda c: c["score"])
    return {
        "pid": int(proc["pid"]),
        "process": WLKS_PROCESS,
        "client": "wlks",
        "source_label": _CLIENT_META["wlks"]["label"],
        "window_title": best["window_title"],
        "window_hwnd": best["window_hwnd"],
        "control_hwnd": best["control_hwnd"],
        "window_visible": best["window_visible"],
        "text": best["text"],
    }


def _norm_ui_text(value: Any) -> str:
    return str(value or "").replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ").strip()


def _read_ttlx_current_text(proc: dict[str, Any]) -> dict[str, Any]:
    """Read the TTLX (.NET WinForms) MySQL exercise page through UIA only.

    TTLX exposes two Edit controls on this page: ``txtTitle`` carries the
    answer-folder note and ``txtQuestion`` the task body.  The raw Win32
    WM_GETTEXT messages used for WLKS do not expose this custom control, so
    use the same dependency-free UIA bridge as the choice-question reader.
    No key, mouse or clipboard input is sent.
    """
    try:
        from .automation import TTLXClient
    except Exception as exc:  # pragma: no cover - only if bundled files are damaged
        raise WlksError(f"加载 TTLX UI Automation 读取器失败：{exc}") from exc
    reader = TTLXClient({"process_name": str(proc.get("name") or TTLX_PROCESS)})
    candidates: list[dict[str, Any]] = []
    errors: list[str] = []
    for top in _pid_top_windows(int(proc["pid"])):
        if not bool(_u.IsWindowVisible(top)):
            continue
        top_title = _window_title(top)
        # Fast path: TTLX leaves hundreds of stale UIA elements alive after
        # navigating; walking all UIA properties can take hundreds of ms.
        # EnumChildWindows + WM_GETTEXT is ordered with the active panel's
        # edits first (question, then "<<答题说明>>" title) and takes only a
        # few ms.  Return as soon as that first active MySQL pair validates;
        # fall back to the full UIA walk only when the native path is absent.
        try:
            _native_root, native_nodes = reader._native_snapshot(top)
        except Exception:
            native_nodes = []
        pending_question = ""
        pending_title = ""
        for native_node in native_nodes:
            if int(native_node.get("control_type") or 0) != 50004:
                continue
            native_text = _norm_ui_text(native_node.get("name"))
            if len(native_text) < 80:
                continue
            if native_text.startswith("<<答题说明>>"):
                if pending_question:
                    native_question, pending_question = pending_question, ""
                    native_title = native_text
                elif not pending_title:
                    pending_title = native_text
                    continue
                else:
                    continue
            else:
                if pending_title:
                    native_question, native_title, pending_title = native_text, pending_title, ""
                elif pending_question:
                    pending_question = native_text
                    continue
                else:
                    pending_question = native_text
                    continue
            native_compact = re.sub(r"\s+", "", native_question).casefold()
            if "mysql" not in native_compact or not any(
                marker in native_compact for marker in ("连接地址", "登录用户名", "端口号")
            ):
                continue
            native_text_full = native_title + "\n" + native_question
            try:
                native_parsed = parse_question(native_text_full, client="ttlx")
            except Exception:
                native_parsed = {}
            if _is_valid_parsed_question(native_parsed):
                return {
                    "pid": int(proc["pid"]),
                    "process": str(proc.get("name") or TTLX_PROCESS),
                    "client": "ttlx",
                    "source_label": _CLIENT_META["ttlx"]["label"],
                    "window_title": top_title,
                    "window_hwnd": int(top),
                    "control_hwnd": 0,
                    "control_id": "native:txtQuestion+txtTitle",
                    "window_visible": True,
                    "text": native_text_full,
                }
        try:
            _root, nodes = reader._collect_nodes(top)
        except Exception as exc:
            detail = str(exc)
            if detail not in errors:
                errors.append(detail)
            continue
        # TTLX keeps earlier question panels alive after the user navigates
        # through the paper, so their UIA elements are still in the same
        # window.  They all report the same rectangle and IsOffscreen often
        # stays false.  The active panel is the first one in raw-view tree
        # order, not the longest text.  Pair each question with its adjacent
        # title in that order and never mix a title from a previous panel.
        entries: list[tuple[str, str]] = []
        for n in nodes:
            aid = str(n.get("automation_id") or "").casefold()
            if aid not in {"txtquestion", "txttitle"}:
                continue
            text_part = _norm_ui_text(n.get("name"))
            if text_part:
                entries.append(("question" if aid == "txtquestion" else "title", text_part))
        for idx, (role, question) in enumerate(entries):
            if role != "question" or len(question) < 80:
                continue
            compact = re.sub(r"\s+", "", question).casefold()
            # The same window also shows choice questions.  Only accept the
            # page when both the MySQL practice markers and an answer-folder
            # or task body are present.
            if "mysql" not in compact or not any(
                marker in compact for marker in ("连接地址", "登录用户名", "端口号")
            ):
                continue
            title = ""
            if idx + 1 < len(entries) and entries[idx + 1][0] == "title":
                title = entries[idx + 1][1]
            elif idx > 0 and entries[idx - 1][0] == "title":
                title = entries[idx - 1][1]
            text = question if not title else title + "\n" + question
            candidate = {
                "text": text,
                "control_hwnd": 0,
                "control_id": "txtQuestion+txtTitle",
                "window_hwnd": int(top),
                "window_title": top_title,
                "window_visible": True,
            }
            # The first panel usually is the live page.  Verify its title is
            # paired with its own task body before accepting it.
            try:
                parsed_candidate = parse_question(text, client="ttlx")
            except Exception:
                parsed_candidate = {}
            if _is_valid_parsed_question(parsed_candidate):
                candidates.insert(0, candidate)
                break
            candidates.append(candidate)
    if not candidates:
        if errors:
            raise WlksError("TTLX 正在运行，但读取 MySQL 页面失败（Windows UI Automation）：" + "；".join(errors[:2]))
        raise WlksError("TTLX 正在运行，但没有读取到 MySQL 实操题目文本（请确认当前在 MySQL 做题页）")
    # Prefer the first verified active panel; otherwise return the earliest
    # marker-looking candidate so read_current_text can report its specifics.
    best = candidates[0]
    return {
        "pid": int(proc["pid"]),
        "process": str(proc.get("name") or TTLX_PROCESS),
        "client": "ttlx",
        "source_label": _CLIENT_META["ttlx"]["label"],
        "window_title": best["window_title"],
        "window_hwnd": best["window_hwnd"],
        "control_hwnd": best["control_hwnd"],
        "control_id": best["control_id"],
        "window_visible": best["window_visible"],
        "text": best["text"],
    }


def _is_valid_parsed_question(parsed: dict[str, Any]) -> bool:
    tasks = parsed.get("tasks") or []
    return 1 <= len(tasks) <= 30 and bool(parsed.get("answer_folder") or parsed.get("database"))


def read_current_text(config: Any = None) -> dict[str, Any]:
    """Return the current MySQL question text from TTLX or WLKS (read-only).

    A running client may be on a choice page rather than its MySQL page.  A
    raw text is accepted only if the shared parser recognizes a practical
    question; otherwise the next supported client is tried.  If no source has
    a valid page, the most specific client error is raised for the UI.
    """
    if os.name != "nt":
        raise WlksError("MySQL 题目读取仅支持 Windows")
    clients = find_mysql_clients(config)
    if not clients:
        ttlx_name = _client_process_name(config)
        raise WlksError(
            "未检测到 WLKS K_CLIENT.EXE 或 TTLX "
            f"{ttlx_name} 练习程序，请先打开客户端并进入 MySQL 题目"
        )
    errors: list[str] = []
    fallback: dict[str, Any] | None = None
    for proc in clients:
        kind = str(proc.get("kind") or "wlks")
        try:
            raw = _read_ttlx_current_text(proc) if kind == "ttlx" else _read_wlks_current_text(proc)
        except WlksError as exc:
            errors.append(str(exc))
            continue
        except Exception as exc:
            errors.append(f"{_CLIENT_META.get(kind, {}).get('short', kind)} 读取失败：{exc}")
            continue
        raw["client"] = kind
        raw["source_label"] = _CLIENT_META.get(kind, _CLIENT_META["wlks"])["label"]
        parsed = parse_question(str(raw.get("text") or ""), client=kind)
        if _is_valid_parsed_question(parsed):
            return raw
        if fallback is None:
            fallback = raw
    if fallback is not None:
        return fallback
    if len(errors) == 1:
        raise WlksError(errors[0])
    raise WlksError("；".join(errors) if errors else "未读取到 MySQL 实操题目")


# --------------------------------------------------------------------------- parsing

_TASK_RE = re.compile(r"^\s*(\d+)\s*[、.．]\s*(.+)$")
_INTRO_SEPARATOR_RE = re.compile(r"^[-=_—─\s]{4,}$")


def _clean_question_intro(lines: list[str]) -> str:
    """Keep the non-task instructions as their own tidy block for the UI."""
    out: list[str] = []
    blank_pending = False
    for raw_line in lines:
        line = raw_line.strip()
        if not line or _INTRO_SEPARATOR_RE.fullmatch(line):
            if out:
                blank_pending = True
            continue
        if blank_pending and out and out[-1] != "":
            out.append("")
        out.append(line)
        blank_pending = False
    while out and out[-1] == "":
        out.pop()
    return "\n".join(out).strip()


def parse_question(text: str, *, client: str = "wlks") -> dict[str, Any]:
    client_key = client if client in _CLIENT_META else "wlks"
    meta = _CLIENT_META[client_key]
    text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    folder_m = re.search(
        r"(?:当前)?(?:试题|答题|考试|考生)文件夹\s*(?:为|是)?\s*[：:]?\s*[“\"']([^”\"']+)[”\"']",
        text,
    )
    if not folder_m:
        # Some TTLX questions show the folder as an unquoted absolute path
        # after a colon (for example ``当前试题文件夹：C:\TTLX\...\1``).
        folder_m = re.search(
            r"(?:当前)?(?:试题|答题|考试|考生)文件夹\s*(?:为|是)?\s*[：:]\s*([A-Za-z]:\\[^\r\n。；;\"“”']+)",
            text,
        )
    answer_folder = folder_m.group(1) if folder_m else ""
    answer_folder = answer_folder.strip().rstrip("，。；;")
    db_m = re.search(
        r"(?:数据库|Database)\s*(?:名称为|名为|为|是|[:：])?\s*([A-Za-z_][A-Za-z0-9_]*)",
        text,
        re.IGNORECASE,
    )
    database = db_m.group(1) if db_m else ""
    host_m = re.search(r"连接地址为\s*([^\s\n]+)", text)
    user_m = re.search(r"登录用户名为\s*([^\s\n]+)", text)
    pwd_empty = bool(re.search(r"密码为空", text))
    pwd_m = re.search(r"密码为\s*([^\s\n]+)", text)
    ports_m = re.search(r"端口号为\s*([^\n]+)", text)
    ports = [int(x) for x in re.findall(r"\d+", ports_m.group(1))] if ports_m else []
    tasks: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    intro_lines: list[str] = []
    for raw_line in text.split("\n"):
        m = _TASK_RE.match(raw_line)
        if m:
            if current:
                current["text"] = current["text"].strip()
                tasks.append(current)
            current = {"no": int(m.group(1)), "text": m.group(2).strip()}
        elif current is not None:
            current["text"] += "\n" + raw_line
        else:
            intro_lines.append(raw_line)
    if current:
        current["text"] = current["text"].strip()
        tasks.append(current)
    title = ""
    if database == "db_bus":
        title = "MySQL 实操 · 公交管理系统 db_bus"
    elif database:
        title = f"MySQL 实操 · {database}"
    else:
        title = f"{meta['short']} MySQL 实操题"
    qid = "wlks-mysql-" + hashlib.sha1(re.sub(r"\s+", "", text).encode("utf-8")).hexdigest()[:12]
    mysql = {
        "host": host_m.group(1) if host_m else "localhost",
        "user": user_m.group(1) if user_m else "root",
        "password": "" if pwd_empty else (pwd_m.group(1) if pwd_m else ""),
        "ports": ports or [6033, 3306],
    }
    return {
        "id": qid,
        "kind": "mysql_practical",
        "type_label": "MySQL 实操",
        "title": title,
        "stem": text,
        "intro": _clean_question_intro(intro_lines),
        "tasks": tasks,
        "answer_folder": answer_folder,
        "database": database,
        "mysql": mysql,
        "answer": "",
        "options": [],
        "explanation": "",
        "mnemonic": "",
        "sources": [meta["label"]],
        "source_ids": [meta["source"]],
        "client": client_key,
        "tags": ["MySQL", "实操"],
    }


def read_and_collect(store: Any, config: Any = None) -> dict[str, Any]:
    raw = read_current_text(config)
    parsed = parse_question(str(raw.get("text") or ""), client=str(raw.get("client") or "wlks"))
    if not _is_valid_parsed_question(parsed):
        raise WlksError("读取到的文本不像 MySQL 实操题目（可能是评分或检测结果窗口），未收集。请回到答题界面后重试")
    parsed["collected_at"] = datetime.now().isoformat(timespec="seconds")
    parsed["source_window"] = raw.get("source_label") or raw.get("window_title") or "答题"
    parsed["source_process"] = raw.get("process") or ""
    parsed["guide_available"] = build_guide(parsed) is not None
    # ``upsert`` merges a repeated practical question under its ORIGINAL id.
    # Returning ``parsed`` here used to hand the UI a fresh hash id that was not
    # in the store; the following wlks_guide / wlks_ai_analyze calls then said
    # "还没有收集到 MySQL 实操题".  Always return the record actually stored.
    saved = store.upsert(parsed)
    return saved


# --------------------------------------------------------------------------- MySQL helpers

def _mysql_settings(config: Any, record: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = dict(config.data.get("mysql") or {}) if hasattr(config, "data") else dict(config or {})
    rec = (record or {}).get("mysql") or {}
    host = str(rec.get("host") or cfg.get("host") or "127.0.0.1")
    if host.casefold() == "localhost":
        host = "127.0.0.1"
    user = str(rec.get("user") or cfg.get("user") or "root")
    password = rec.get("password") if rec.get("password") is not None else cfg.get("password", "")
    ports = []
    for p in list(rec.get("ports") or []) + [cfg.get("port"), cfg.get("fallback_port"), 6033, 3306]:
        try:
            pi = int(p)
        except Exception:
            continue
        if pi not in ports:
            ports.append(pi)
    database = str((record or {}).get("database") or cfg.get("database") or "db_bus")
    return {"host": host, "user": user, "password": str(password or ""), "ports": ports, "database": database}


def _connect(config: Any, record: dict[str, Any] | None = None, *, database: str | None = None):
    try:
        import pymysql
        import pymysql.cursors
    except Exception as exc:  # pragma: no cover
        raise WlksError(f"内置的 PyMySQL 加载失败，请确认 ttlx_agent\\_vendor 完整：{exc}") from exc
    st = _mysql_settings(config, record)
    db = st["database"] if database is None else database
    errors: list[str] = []
    for port in st["ports"]:
        try:
            conn = pymysql.connect(
                host=st["host"], port=port, user=st["user"], password=st["password"],
                database=db or None, charset="utf8mb4", autocommit=True,
                connect_timeout=2, read_timeout=20, write_timeout=20,
                cursorclass=pymysql.cursors.Cursor,
            )
            return conn, port
        except Exception as exc:
            errors.append(f"{st['host']}:{port} → {exc}")
    raise WlksError("无法连接练习 MySQL：" + "；".join(errors[:3]))


def _json_value(v: Any) -> Any:
    if v is None or isinstance(v, (str, int, float, bool)):
        return v
    if isinstance(v, (bytes, bytearray)):
        return v.decode("utf-8", errors="replace")
    if isinstance(v, datetime):
        return v.isoformat(sep=" ")
    try:
        return float(v)
    except Exception:
        return str(v)


def mysql_status(config: Any, record: dict[str, Any] | None = None) -> dict[str, Any]:
    clients = find_mysql_clients(config)
    wlks_running = any(c.get("kind") == "wlks" for c in clients)
    ttlx_running = any(c.get("kind") == "ttlx" for c in clients)
    base: dict[str, Any] = {
        "wlks_running": wlks_running,
        "ttlx_running": ttlx_running,
        "mysql_clients": clients,
        "pid": clients[0]["pid"] if clients else 0,
    }
    try:
        conn, port = _connect(config, record)
    except Exception as exc:
        base.update({"connected": False, "error": str(exc)})
        # The server may be running while the practice database has not been
        # initialised (or was reset).  Report that distinction clearly.
        try:
            conn2, port2 = _connect(config, record, database="")
            with conn2.cursor() as cur:
                cur.execute("SHOW DATABASES")
                dbs = [r[0] for r in cur.fetchall()]
            conn2.close()
            st = _mysql_settings(config, record)
            base.update({
                "server_online": True,
                "port": port2,
                "host": st["host"],
                "user": st["user"],
                "database": st["database"],
                "databases": dbs,
                "error": f"MySQL 服务器在线（:{port2}），但数据库 {st['database']} 不存在（练习环境尚未初始化或已被重置）",
            })
        except Exception:
            pass
        return base
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT VERSION()")
            version = cur.fetchone()[0]
            cur.execute("SELECT DATABASE()")
            db = cur.fetchone()[0]
            cur.execute("SHOW TABLES")
            tables = [r[0] for r in cur.fetchall()]
        st = _mysql_settings(config, record)
        base.update({"connected": True, "server_online": True, "host": st["host"], "port": port, "user": st["user"], "database": db or st["database"], "version": version, "tables": tables})
    finally:
        conn.close()
    return base


def run_sql(config: Any, sql: str, record: dict[str, Any] | None = None) -> dict[str, Any]:
    sql = (sql or "").strip()
    if not sql:
        raise WlksError("SQL 为空")
    conn, port = _connect(config, record)
    try:
        with conn.cursor() as cur:
            cur.execute(sql)
            if cur.description:
                cols = [d[0] for d in cur.description]
                rows = [[_json_value(v) for v in row] for row in cur.fetchall()]
                return {"ok": True, "kind": "result", "columns": cols, "rows": rows[:300], "rowcount": len(rows), "truncated": len(rows) > 300, "port": port}
            return {"ok": True, "kind": "exec", "rowcount": cur.rowcount, "lastrowid": cur.lastrowid, "port": port}
    except Exception as exc:
        raise WlksError(f"SQL 执行失败：{exc}") from exc
    finally:
        conn.close()


def get_schema_text(config: Any, record: dict[str, Any] | None = None) -> str:
    conn, _port = _connect(config, record)
    parts: list[str] = []
    try:
        with conn.cursor() as cur:
            cur.execute("SHOW TABLES")
            tables = [r[0] for r in cur.fetchall()]
            for t in tables:
                cur.execute(f"SHOW CREATE TABLE `{t}`")
                row = cur.fetchone()
                parts.append(f"-- table {t}\n{row[1] if len(row) > 1 else row[0]};")
            cur.execute("SHOW FULL TABLES WHERE Table_type='VIEW'")
            for (v,) in cur.fetchall():
                cur.execute(f"SHOW CREATE VIEW `{v}`")
                row = cur.fetchone()
                parts.append(f"-- view {v}\n{row[1]};")
    finally:
        conn.close()
    return "\n\n".join(parts)


# --------------------------------------------------------------------------- guide apply / verify

def _backup_answer_files(record: dict[str, Any], guide: dict[str, Any]) -> list[dict[str, str]]:
    folder = Path(record.get("answer_folder") or "")
    if not folder.is_dir():
        raise WlksError(f"答题文件夹不存在：{folder}")
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backups: list[dict[str, str]] = []
    for step in guide.get("steps") or []:
        fname = step.get("file")
        if not fname:
            continue
        target = folder / fname
        if target.is_file():
            bak = target.with_name(target.name + f".bak-{stamp}")
            shutil.copy2(target, bak)
            backups.append({"file": str(target), "backup": str(bak)})
    return backups


def _strip_sql_fence(text: str) -> str:
    t = str(text or "").strip()
    if t.startswith("```"):
        t = re.sub(r"^```[A-Za-z0-9_+.-]*\s*", "", t)
        t = re.sub(r"\s*```$", "", t)
    return t.strip()


_SQL_WRITE_KEYWORDS = frozenset({
    "ALTER", "CALL", "CREATE", "DELETE", "DROP", "GRANT", "INSERT", "LOAD",
    "RENAME", "REPLACE", "REVOKE", "TRUNCATE", "UPDATE",
})
_SQL_READ_ONLY_KEYWORDS = frozenset({"SELECT", "SHOW", "DESC", "DESCRIBE", "EXPLAIN", "WITH"})
_SQL_TEMPLATE_BLANK_RE = re.compile(r"【\s*[?？]?\s*】")
_SQL_DDL_MODIFIER_RE = re.compile(
    r"^(?:OR\s+REPLACE|ALGORITHM\s*=\s*\w+|"
    r"DEFINER\s*=\s*(?:`[^`]*`|'[^']*'|[\w.$-]+)(?:\s*@\s*(?:`[^`]*`|'[^']*'|[\w.$-]+))?|"
    r"SQL\s+SECURITY\s+\w+|AGGREGATE)\s*",
    re.IGNORECASE,
)
_SQL_DDL_KINDS = (
    "TABLE|VIEW|TRIGGER|PROCEDURE|FUNCTION|EVENT|DATABASE|SCHEMA|INDEX"
)
_VERIFIABLE_DB_OBJECTS = frozenset({"table", "view", "trigger", "procedure", "function", "event"})


def _sql_after_comments(text: str) -> str:
    """Return SQL without a BOM or leading SQL comments (for classification)."""
    s = str(text or "").lstrip("\ufeff \t\r\n")
    while True:
        s = s.lstrip()
        if s.startswith("--") or s.startswith("#"):
            newline = s.find("\n")
            s = "" if newline < 0 else s[newline + 1:]
            continue
        if s.startswith("/*"):
            end = s.find("*/", 2)
            s = "" if end < 0 else s[end + 2:]
            continue
        return s


def _sql_main_keyword(text: str) -> str:
    match = re.match(r"^([A-Za-z]+)", _sql_after_comments(text))
    return match.group(1).upper() if match else ""


def _sql_is_database_write(text: str) -> bool:
    """True when executing the text can create/change persisted DB state."""
    return _sql_main_keyword(text) in _SQL_WRITE_KEYWORDS


def _unquote_db_identifier(value: str) -> str:
    t = str(value or "").strip()
    if len(t) >= 2 and t.startswith("`") and t.endswith("`"):
        t = t[1:-1].replace("``", "`")
    return t


def _created_object(statement: str) -> tuple[str, str | None, str] | None:
    """Extract the object created by CREATE TABLE/VIEW/TRIGGER/PROCEDURE/... .

    Only the leading definition statement is classified.  This is used to
    ensure a completed TRIGGER/PROCEDURE answer file is also executed in MySQL
    and to verify the persisted object exists after execution.
    """
    text = _sql_after_comments(_strip_sql_fence(statement))
    if not re.match(r"^CREATE\b", text, re.IGNORECASE):
        return None
    tail = text[len("CREATE"):].lstrip()
    # CREATE OR REPLACE / ALGORITHM=... / DEFINER=... / SQL SECURITY ...
    while True:
        modifier = _SQL_DDL_MODIFIER_RE.match(tail)
        if not modifier:
            break
        tail = tail[modifier.end():].lstrip()
    head = re.match(
        rf"^({_SQL_DDL_KINDS})\s+(?:IF\s+NOT\s+EXISTS\s+)?",
        tail,
        re.IGNORECASE,
    )
    if not head:
        return None
    kind = head.group(1).lower()
    rest = tail[head.end():]
    ident = re.match(
        r"^(?:(`[^`]+`|[A-Za-z_][\w$]*)\s*\.\s*)?(`[^`]+`|[A-Za-z_][\w$]*)",
        rest,
    )
    if not ident:
        return None
    if ident.group(1):
        return kind, _unquote_db_identifier(ident.group(1)), _unquote_db_identifier(ident.group(2))
    return kind, None, _unquote_db_identifier(ident.group(2))


def _apply_file_database_sql(step: dict[str, Any]) -> dict[str, Any]:
    """Make a completed SQL-bearing answer file authoritative for the DB.

    TTLX trigger/stored-procedure tasks grade *both* the filled template file
    and the object persisted in MySQL.  The AI has occasionally returned only
    ``file`` + ``content`` for these tasks, which left the database unchanged.
    Detect executable SQL in the file and merge that exact CREATE statement
    into the step's ``sql`` list.  Pure read-only SELECT answer files stay
    file-only because they do not persist anything.
    """
    file_name = step.get("file")
    content = step.get("content")
    if not file_name or not isinstance(content, str):
        return step
    if _SQL_TEMPLATE_BLANK_RE.search(content):
        raise WlksError(f"第 {step.get('no')} 步的答案文件仍含未填写的【】标记，拒绝写入")
    statement = _strip_sql_fence(content)
    if not _sql_is_database_write(statement):
        if not step.get("sql") and _sql_main_keyword(statement) not in _SQL_READ_ONLY_KEYWORDS:
            raise WlksError(
                f"第 {step.get('no')} 步只有答案文件 {file_name}，内容不是数据库可执行 SQL；"
                "不会只写本地文件冒充完成，请在方案的 sql 中提供实际数据库操作"
            )
        return step
    sql = [
        _strip_sql_fence(item)
        for item in (step.get("sql") or [])
        if isinstance(item, str) and _strip_sql_fence(item)
    ]
    target = _created_object(statement)
    if target is not None:
        existing = next(
            (i for i, item in enumerate(sql) if _created_object(item) == target),
            None,
        )
        if existing is None:
            sql.append(statement)
        else:
            # The scored template file and the persisted object must be the
            # same definition, so never execute a divergent AI rewrite here.
            sql[existing] = statement
    elif statement not in sql:
        sql.append(statement)
    step["sql"] = sql
    step["sql_from_file"] = True
    step["kind"] = "sql_file"
    return step


def _created_object_exists(conn: Any, kind: str, schema: str | None, name: str) -> tuple[bool, str]:
    """Query information_schema to prove the DDL object exists after apply."""
    with conn.cursor() as cur:
        cur.execute("SELECT DATABASE()")
        row = cur.fetchone()
        current = str(row[0]) if row and row[0] else ""
    target_schema = schema or current
    if kind == "table":
        with conn.cursor() as cur:
            cur.execute(
                "SELECT TABLE_TYPE FROM information_schema.TABLES "
                "WHERE TABLE_SCHEMA=%s AND TABLE_NAME=%s",
                (target_schema, name),
            )
            found = cur.fetchone()
        ok = bool(found) and str(found[0]).upper() == "BASE TABLE"
        return ok, f"{target_schema}.{name}"
    if kind == "view":
        with conn.cursor() as cur:
            cur.execute(
                "SELECT TABLE_TYPE FROM information_schema.TABLES "
                "WHERE TABLE_SCHEMA=%s AND TABLE_NAME=%s",
                (target_schema, name),
            )
            found = cur.fetchone()
        ok = bool(found) and str(found[0]).upper() == "VIEW"
        return ok, f"{target_schema}.{name}"
    if kind == "trigger":
        with conn.cursor() as cur:
            cur.execute(
                "SELECT ACTION_TIMING, EVENT_MANIPULATION, EVENT_OBJECT_TABLE "
                "FROM information_schema.TRIGGERS WHERE TRIGGER_SCHEMA=%s AND TRIGGER_NAME=%s",
                (target_schema, name),
            )
            found = cur.fetchone()
        detail = f"{target_schema}.{name}"
        if found:
            detail += f" · {found[0]} {found[1]} ON {found[2]}"
        return bool(found), detail
    if kind in {"procedure", "function"}:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT ROUTINE_TYPE FROM information_schema.ROUTINES "
                "WHERE ROUTINE_SCHEMA=%s AND ROUTINE_NAME=%s AND ROUTINE_TYPE=%s",
                (target_schema, name, kind.upper()),
            )
            found = cur.fetchone()
        return bool(found), f"{target_schema}.{name}"
    if kind == "event":
        with conn.cursor() as cur:
            cur.execute(
                "SELECT STATUS FROM information_schema.EVENTS "
                "WHERE EVENT_SCHEMA=%s AND EVENT_NAME=%s",
                (target_schema, name),
            )
            found = cur.fetchone()
        return bool(found), f"{target_schema}.{name}" + (f" · {found[0]}" if found else "")
    return False, f"不支持的数据库对象类型：{kind}"


def answer_file_templates(record: dict[str, Any]) -> list[dict[str, str]]:
    """Read small top-level answer files to give the AI the real templates.

    TTLX trigger/procedure tasks forbid changing any code outside ``【  】``
    blanks.  Without seeing the original file the AI used to rewrite the
    whole program.  Exclude backups and MySQL's data directory; only small
    .txt / .sql answer files directly inside the question folder are included.
    """
    folder = Path(record.get("answer_folder") or "")
    if not folder.is_dir():
        return []
    out: list[dict[str, str]] = []
    try:
        entries = sorted(folder.iterdir(), key=lambda p: p.name.casefold())
    except OSError:
        return []
    for path in entries:
        try:
            if not path.is_file() or path.suffix.casefold() not in {".txt", ".sql"}:
                continue
            if ".bak-" in path.name or path.stat().st_size > 64 * 1024:
                continue
            content = path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError):
            continue
        out.append({"name": path.name, "content": content})
    return out


def normalize_ai_plan(content: str) -> dict[str, Any]:
    """Parse the structured JSON answer used by the MySQL AI helper.

    The model returns ``{"markdown": "...", "steps": [...]}``.  Only the
    explicit fields ``sql`` / ``file`` + ``content`` are executed by
    :func:`apply_ai_plan`; explanatory Markdown is never executed as SQL.
    """
    text = str(content or "").strip()
    if not text:
        raise WlksError("AI 返回内容为空")
    if text.startswith("```"):
        text = re.sub(r"^```[A-Za-z0-9_+.-]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text).strip()
    obj: Any = None
    try:
        obj = json.loads(text)
    except Exception:
        decoder = json.JSONDecoder()
        for match in re.finditer(r"\{", text):
            try:
                candidate, _end = decoder.raw_decode(text[match.start():])
            except Exception:
                continue
            if isinstance(candidate, dict) and isinstance(candidate.get("steps"), list):
                obj = candidate
                break
    if not isinstance(obj, dict) or not isinstance(obj.get("steps"), list):
        raise WlksError("AI 返回的不是可执行方案（缺少合法 JSON 的 steps 字段）")
    steps: list[dict[str, Any]] = []
    for idx, raw in enumerate(obj.get("steps") or [], 1):
        if not isinstance(raw, dict):
            continue
        try:
            no = int(raw.get("no") or idx)
        except (TypeError, ValueError):
            no = idx
        title = str(raw.get("title") or f"第 {no} 步").strip()
        raw_sql = raw.get("sql") or []
        if isinstance(raw_sql, str):
            raw_sql = [raw_sql]
        if not isinstance(raw_sql, list):
            raw_sql = []
        sql = [_strip_sql_fence(stmt) for stmt in raw_sql if str(stmt or "").strip()]
        sql = [stmt for stmt in sql if stmt]
        raw_file = raw.get("file")
        file_name: str | None = None
        file_content: str | None = None
        if isinstance(raw_file, str) and raw_file.strip() and raw_file.strip().lower() not in {"null", "none"}:
            candidate_name = raw_file.strip().replace("\\", "/").split("/")[-1].strip()
            if not candidate_name or candidate_name in {".", ".."} or any(ch in candidate_name for ch in '<>:"|?*'):
                raise WlksError(f"第 {no} 步的答案文件名不合法: {raw_file!r}")
            if not isinstance(raw.get("content"), str) or not str(raw.get("content") or "").strip():
                raise WlksError(f"第 {no} 步要求写文件 {candidate_name}，但 content 为空")
            file_name = candidate_name
            file_content = str(raw["content"])
            if _SQL_TEMPLATE_BLANK_RE.search(file_content):
                raise WlksError(f"第 {no} 步答案文件 {candidate_name} 仍含未填写的【】标记，拒绝写入")
        for stmt in sql:
            if _SQL_TEMPLATE_BLANK_RE.search(stmt):
                raise WlksError(f"第 {no} 步 SQL 仍含未填写的【】标记，拒绝执行")
        if not sql and not file_name:
            continue
        step = {
            "no": no, "title": title,
            "kind": "sql_file" if (file_name and sql) else ("file" if file_name else "sql"),
            "sql": sql, "file": file_name, "content": file_content,
        }
        steps.append(_apply_file_database_sql(step))
    if not steps:
        raise WlksError("AI 方案里没有任何可执行的 SQL 或答案文件")
    steps.sort(key=lambda s: int(s["no"]))
    return {"markdown": str(obj.get("markdown") or "").strip(), "steps": steps}


def save_ai_answer(
    store: Any, question_id: str | None, *, markdown: str, steps: list[dict[str, Any]],
    model: str = "", latency_ms: int | None = None, max_tokens: int | None = None,
    truncated: bool = False, plan_error: str = "",
) -> dict[str, Any]:
    """Persist a complete AI-generated MySQL solution in the local question bank.

    Only executable plans (validated steps) are cached; a truncated or
    unparseable answer never overwrites a previously saved good plan.  The
    cached markdown + steps make the next read of the same practical question
    usable offline without calling AI again.
    """
    record = store.get(question_id) if question_id else None
    if not record or record.get("kind") != "mysql_practical":
        raise WlksError("没有找到要保存 MySQL 解答的题目记录")
    if truncated or not isinstance(steps, list) or not steps:
        raise WlksError("AI 方案不完整，没有可执行步骤；未保存为题库答案")
    answer = {
        "version": 1,
        "markdown": str(markdown or "").strip(),
        "steps": json.loads(json.dumps(steps, ensure_ascii=False)),
        "model": str(model or ""),
        "latency_ms": int(latency_ms) if isinstance(latency_ms, (int, float)) else None,
        "max_tokens": int(max_tokens) if isinstance(max_tokens, (int, float)) else None,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "truncated": False,
        "plan_ready": True,
        "plan_error": str(plan_error or ""),
    }
    updated = dict(record)
    updated["mysql_answer"] = answer
    saved = store.upsert(updated)
    return {"record": saved, "answer": answer}


def apply_ai_plan(
    store: Any, config: Any, question_id: str | None,
    steps: list[dict[str, Any]], *, confirm: bool = False,
) -> dict[str, Any]:
    """Execute an AI-generated step plan after explicit confirmation.

    Existing answer files are backed up first.  SQL is executed on the current
    practice database *and* file contents are written to the question's
    answer folder (names are restricted to a single file name).  A completed
    trigger/procedure file is also merged into the SQL list so writing the txt
    alone can never claim the database side was done.  CREATE objects are
    read back from information_schema after execution.
    """
    if not confirm:
        raise WlksError("写入练习数据库/答题文件前需要明确确认")
    record = store.get(question_id) if question_id else None
    if record is None:
        record = next((it for it in store.items if it.get("kind") == "mysql_practical"), None)
    if not record:
        raise WlksError("还没有收集到 MySQL 实操题，请先点击「读取当前题目」")
    if not isinstance(steps, list) or not steps:
        raise WlksError("AI 方案为空，请先重新进行 AI 解析")
    folder = Path(record.get("answer_folder") or "")
    clean_steps: list[dict[str, Any]] = []
    for raw_step in sorted((s for s in steps if isinstance(s, dict)), key=lambda s: int(s.get("no") or 0)):
        step = dict(raw_step)
        step["sql"] = [
            _strip_sql_fence(stmt)
            for stmt in (raw_step.get("sql") or [])
            if isinstance(stmt, str) and _strip_sql_fence(stmt)
        ]
        clean_steps.append(_apply_file_database_sql(step))
    for step in clean_steps:
        fname = step.get("file")
        if fname and (not isinstance(fname, str) or Path(fname).name != fname or fname in {".", ".."}):
            raise WlksError(f"第 {step.get('no')} 步的答案文件名不合法: {fname!r}")
    need_files = any(step.get("file") for step in clean_steps)
    if need_files and not folder.is_dir():
        raise WlksError(f"答题文件夹不存在：{folder}")
    backups = _backup_answer_files(record, {"steps": clean_steps}) if need_files else []
    results: list[dict[str, Any]] = []
    conn = None
    port: int | None = None
    object_refs: list[tuple[int, str, str | None, str]] = []
    object_checks: list[dict[str, Any]] = []
    db_objects: list[dict[str, Any]] = []
    try:
        conn, port = _connect(config, record)
        with conn.cursor() as cur:
            for step in clean_steps:
                item: dict[str, Any] = {
                    "no": int(step.get("no") or 0), "title": str(step.get("title") or ""),
                    "ok": False, "sql_count": len(step.get("sql") or []),
                    "sql_executed": 0, "rowcount": 0,
                    "sql_from_file": bool(step.get("sql_from_file")), "file": None,
                }
                try:
                    for stmt in step.get("sql") or []:
                        cur.execute(stmt)
                        item["sql_executed"] += 1
                        try:
                            affected = int(cur.rowcount or 0)
                        except Exception:
                            affected = 0
                        if affected > 0:
                            item["rowcount"] += affected
                        created = _created_object(stmt)
                        if created is not None and created[0] in _VERIFIABLE_DB_OBJECTS:
                            object_refs.append((item["no"], created[0], created[1], created[2]))
                    if step.get("file"):
                        target = folder / str(step["file"])
                        target.write_bytes(str(step.get("content") or "").encode("utf-8"))
                        item["file"] = str(target)
                    item["ok"] = True
                    parts: list[str] = []
                    if item["sql_executed"]:
                        parts.append(f"数据库 SQL 已执行 {item['sql_executed']} 条")
                        if item["rowcount"]:
                            parts.append(f"影响 {item['rowcount']} 行")
                    if step.get("file"):
                        parts.append("答案文件已写入")
                    item["detail"] = "，".join(parts) or "操作已完成"
                except Exception as exc:
                    item["detail"] = f"{type(exc).__name__}: {exc}"
                    results.append(item)
                    return {"ok": False, "results": results, "failed_step": item["no"], "message": f"第 {item['no']} 步失败：{exc}", "backups": backups}
                results.append(item)
        # Prove persisted DDL objects exist in MySQL after successful execution.
        for step_no, kind, schema, name in object_refs:
            exists, detail = _created_object_exists(conn, kind, schema, name)
            object_checks.append({
                "name": f"{step_no}. 数据库对象 {kind.upper()} {name} 已保存",
                "ok": exists,
                "detail": detail if exists else f"执行后在数据库中未找到：{detail}",
            })
            db_objects.append({
                "step": step_no, "kind": kind, "name": name,
                "schema": schema or "", "exists": exists, "detail": detail,
            })
    finally:
        if conn is not None:
            conn.close()
    checks: list[dict[str, Any]] = list(object_checks)
    for step in clean_steps:
        no = int(step.get("no") or 0)
        if step.get("file"):
            target = folder / str(step["file"])
            try:
                actual = target.read_text(encoding="utf-8-sig")
                same = actual.replace("\r\n", "\n").rstrip("\n") == str(step.get("content") or "").replace("\r\n", "\n").rstrip("\n")
                checks.append({"name": f"{no}. 答案文件 {step['file']} 回读一致", "ok": same, "detail": str(target)})
            except Exception as exc:
                checks.append({"name": f"{no}. 答案文件 {step['file']} 可回读", "ok": False, "detail": str(exc)})
        if step.get("sql"):
            result_item = next((r for r in results if r.get("no") == no), {})
            checks.append({
                "name": f"{no}. 数据库 SQL 已执行（{len(step['sql'])} 条）",
                "ok": bool(result_item.get("ok")) and int(result_item.get("sql_executed") or 0) == len(step["sql"]),
                "detail": "执行过程中未报错；影响行数 " + str(result_item.get("rowcount") or 0),
            })
    all_ok = all(c["ok"] for c in checks)
    return {
        "ok": all_ok, "results": results, "backups": backups,
        "verification": {"ok": all_ok, "checks": checks, "port": port, "db_objects": db_objects},
        "message": "AI 方案已写入数据库并完成对象 / 文件回读校验" if all_ok else "AI 方案已执行，但部分数据库对象或文件回读校验未通过，请检查",
    }


def apply_guide(store: Any, config: Any, question_id: str | None, *, confirm: bool = False) -> dict[str, Any]:
    if not confirm:
        raise WlksError("写回练习数据库/答题文件前需要明确确认")
    record = store.get(question_id) if question_id else None
    if record is None:
        # fall back to the most recently collected practical question
        record = next((it for it in store.items if it.get("kind") == "mysql_practical"), None)
    if not record:
        raise WlksError("还没有收集到 MySQL 实操题，请先点击「读取当前题目」")
    guide = build_guide(record)
    if not guide:
        raise WlksError("当前题目暂无内置参考解答，请使用 AI 解析或 SQL 编辑器")
    folder = Path(record.get("answer_folder") or "")
    if not folder.is_dir():
        raise WlksError(f"答题文件夹不存在：{folder}")
    backups = _backup_answer_files(record, guide)
    results: list[dict[str, Any]] = []
    conn = None
    try:
        conn, _port = _connect(config, record)
        with conn.cursor() as cur:
            for step in guide["steps"]:
                item: dict[str, Any] = {"no": step["no"], "title": step["title"], "ok": False, "sql_count": len(step.get("sql") or []), "file": None}
                try:
                    for stmt in step.get("sql") or []:
                        cur.execute(stmt)
                    if step.get("file"):
                        target = folder / step["file"]
                        target.write_bytes((step.get("content") or "").encode("utf-8"))
                        item["file"] = str(target)
                    item["ok"] = True
                    item["detail"] = "SQL 已执行" + ("，答案文件已写入" if step.get("file") else "")
                except Exception as exc:
                    item["detail"] = f"{type(exc).__name__}: {exc}"
                    results.append(item)
                    return {"ok": False, "results": results, "failed_step": step["no"], "message": f"第 {step['no']} 步失败：{exc}", "backups": backups}
                results.append(item)
    finally:
        if conn is not None:
            conn.close()
    verification = verify_guide(record, config, guide)
    return {"ok": bool(verification.get("ok")), "results": results, "verification": verification, "backups": backups, "message": "全部步骤已执行，校验通过" if verification.get("ok") else "步骤已执行，但部分校验未通过，请查看校验详情"}


def verify_guide(record: dict[str, Any], config: Any, guide: dict[str, Any] | None = None) -> dict[str, Any]:
    guide = guide or build_guide(record)
    checks: list[dict[str, Any]] = []
    folder = Path(record.get("answer_folder") or "")

    def check(name: str, ok: bool, detail: str = "") -> None:
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    try:
        conn, port = _connect(config, record)
    except Exception as exc:
        return {"ok": False, "checks": [{"name": "MySQL 连接", "ok": False, "detail": str(exc)}], "port": None}
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT COLUMN_NAME, COLUMN_TYPE, COLUMN_KEY, EXTRA FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='t_admin' ORDER BY ORDINAL_POSITION")
            cols = {r[0]: {"type": r[1], "key": r[2], "extra": r[3]} for r in cur.fetchall()}
            ok_admin = "id" in cols and "auto_increment" in (cols["id"]["extra"] or "").lower() and cols["id"]["key"] == "PRI" and cols.get("username", {}).get("type", "").startswith("varchar(20)") and cols.get("password", {}).get("type", "").startswith("varchar(20)")
            check("1. t_admin 表结构（id 主键自增 / username、password varchar(20)）", ok_admin, json.dumps(cols, ensure_ascii=False))
            cur.execute("SELECT id, name, sex, age, salary FROM t_driver WHERE id=10031")
            row = cur.fetchone()
            check("2. 司机 10031 李常德 男 34 7200", row is not None and str(row[1]) == "李常德" and str(row[2]) == "男" and int(row[3]) == 34 and float(row[4]) == 7200.0, str(row))
            cur.execute("SELECT linenum FROM t_bus WHERE id=10019")
            row = cur.fetchone()
            check("3. 公交 10019 线路号 572", row is not None and str(row[0]) == "572", str(row))
            cur.execute("SELECT COUNT(*) FROM t_attendance WHERE id=10012")
            row = cur.fetchone()
            check("4. 发车记录 10012 已删除", row is not None and int(row[0]) == 0, str(row))
            cur.execute("SELECT COUNT(*) FROM information_schema.VIEWS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='v_attendance'")
            check("7. 视图 v_attendance 已创建", int(cur.fetchone()[0]) == 1)
            cur.execute("SELECT COUNT(*) FROM information_schema.TRIGGERS WHERE TRIGGER_SCHEMA=DATABASE() AND TRIGGER_NAME='driver_delete'")
            check("8. 触发器 driver_delete 已创建", int(cur.fetchone()[0]) == 1)
            cur.execute("SELECT COUNT(*) FROM information_schema.ROUTINES WHERE ROUTINE_SCHEMA=DATABASE() AND ROUTINE_NAME='pro_GetDriverName' AND ROUTINE_TYPE='PROCEDURE'")
            check("9. 存储过程 pro_GetDriverName 已创建", int(cur.fetchone()[0]) == 1)
            # Query previews
            try:
                cur.execute("SELECT linenum AS `线路号码`, COUNT(*) AS `公交数量` FROM t_bus GROUP BY linenum ORDER BY linenum")
                rows = cur.fetchall()
                check("5. 各线路公交数量可查询", len(rows) > 0, f"{len(rows)} 行")
            except Exception as exc:
                check("5. 各线路公交数量可查询", False, str(exc))
            try:
                cur.execute("SELECT b.platenum AS `公交车牌号`, b.linenum AS `线路号码`, d.name AS `司机姓名`, a.starttime AS `发车时间` FROM t_attendance a JOIN t_bus b ON a.b_id=b.id JOIN t_driver d ON a.d_id=d.id WHERE DATE(a.starttime)='2023-08-01'")
                rows = cur.fetchall()
                check("6. 2023-08-01 发车信息可查询", len(rows) > 0, f"{len(rows)} 行")
            except Exception as exc:
                check("6. 2023-08-01 发车信息可查询", False, str(exc))
            # Stored procedure smoke test
            try:
                cur.execute("SELECT b.platenum FROM t_attendance a JOIN t_bus b ON a.b_id=b.id LIMIT 1")
                plate_row = cur.fetchone()
                if plate_row:
                    cur.execute("CALL pro_GetDriverName(%s, @ttlx_dn)", (plate_row[0],))
                    cur.execute("SELECT @ttlx_dn")
                    dn = cur.fetchone()[0]
                    check("9b. 存储过程调用测试", dn is not None and str(dn) != "", f"车牌 {plate_row[0]} → {dn}")
                else:
                    check("9b. 存储过程调用测试", False, "没有可测试的发车数据")
            except Exception as exc:
                check("9b. 存储过程调用测试", False, str(exc))
    finally:
        conn.close()
    for step in guide.get("steps") or []:
        fname = step.get("file")
        if not fname:
            continue
        target = folder / fname
        try:
            actual = target.read_text(encoding="utf-8-sig")
            ok = actual.replace("\r\n", "\n").strip() == (step.get("content") or "").replace("\r\n", "\n").strip() and "【？】" not in actual
            check(f"{step['no']}. 答案文件 {fname}", ok, "已写入且无占位符" if ok else "内容不一致或仍含占位符")
        except Exception as exc:
            check(f"{step['no']}. 答案文件 {fname}", False, str(exc))
    return {"ok": all(c["ok"] for c in checks), "checks": checks, "port": port}

def verify_ai_plan(
    record: dict[str, Any], config: Any, steps: list[dict[str, Any]],
    *, apply_result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Read back the database objects and answer files described by a plan.

    This never re-executes SQL: it only proves what is actually persisted in
    MySQL (created objects) and on disk (answer files), plus records whether
    data-changing SQL was already applied in this session.
    """
    checks: list[dict[str, Any]] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        checks.append({"name": name, "ok": bool(ok), "detail": str(detail or "")})

    clean_steps = [s for s in (steps or []) if isinstance(s, dict)]
    if not clean_steps:
        raise WlksError("还没有可校验的方案，请先完成「仅解题」或「AI 解析」")
    folder = Path(record.get("answer_folder") or "")
    if folder.is_dir():
        check("答题文件夹存在", True, str(folder))
    else:
        check("答题文件夹存在", False, str(folder))
    applied_steps: dict[int, dict[str, Any]] = {}
    if isinstance(apply_result, dict):
        for item in apply_result.get("results") or []:
            if isinstance(item, dict):
                try:
                    applied_steps[int(item.get("no") or 0)] = item
                except Exception:
                    continue
    conn = None
    port: int | None = None
    try:
        conn, port = _connect(config, record)
        check("MySQL 连接", True, f"{record.get('database') or ''} :{port}")
    except Exception as exc:
        check("MySQL 连接", False, str(exc))
    try:
        for step in clean_steps:
            no = int(step.get("no") or 0)
            title = str(step.get("title") or "步骤")
            sql = [str(s) for s in (step.get("sql") or []) if str(s).strip()]
            created_any = False
            if conn is not None:
                for stmt in sql:
                    created = _created_object(stmt)
                    if created is not None and created[0] in _VERIFIABLE_DB_OBJECTS:
                        created_any = True
                        exists, detail = _created_object_exists(conn, *created)
                        check(
                            f"{no}. {title} · 数据库对象 {created[0].upper()} {created[2]} 已保存",
                            exists,
                            detail if exists else f"数据库中未找到：{detail}",
                        )
            if sql and not created_any:
                result_item = applied_steps.get(no)
                if result_item and result_item.get("ok"):
                    check(
                        f"{no}. {title} · 数据库 SQL 已执行（{len(sql)} 条）",
                        True,
                        f"影响 {int(result_item.get('rowcount') or 0)} 行",
                    )
                elif all(_sql_main_keyword(s) in _SQL_READ_ONLY_KEYWORDS for s in sql):
                    check(f"{no}. {title} · 查询 SQL 已就绪（{len(sql)} 条）", True, "只读语句无需写入")
                else:
                    check(f"{no}. {title} · 数据库 SQL 已写入（{len(sql)} 条）", False, "尚未执行写入，请先点击「写入答案」")
            fname = step.get("file")
            if fname:
                target = folder / str(fname)
                try:
                    actual = target.read_text(encoding="utf-8-sig")
                    same = (
                        actual.replace("\r\n", "\n").rstrip("\n")
                        == str(step.get("content") or "").replace("\r\n", "\n").rstrip("\n")
                    )
                    check(
                        f"{no}. {title} · 答案文件 {fname} 回读一致",
                        same,
                        str(target) if same else "文件内容与当前方案不一致",
                    )
                except Exception as exc:
                    check(f"{no}. {title} · 答案文件 {fname} 可回读", False, str(exc))
    finally:
        if conn is not None:
            conn.close()
    passed = sum(1 for c in checks if c["ok"])
    ok = bool(checks) and passed == len(checks)
    return {
        "ok": ok,
        "checks": checks,
        "port": port,
        "message": (
            f"回读校验通过：{passed}/{len(checks)} 项"
            if ok else f"回读校验未完全通过：{passed}/{len(checks)} 项"
        ),
    }


def build_mysql_report(
    record: dict[str, Any], markdown: str, steps: list[dict[str, Any]], *,
    model: str = "", mode: str = "",
    apply_result: dict[str, Any] | None = None,
    verification: dict[str, Any] | None = None,
) -> str:
    """Build a self-contained Markdown report for one MySQL practical task."""
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    lines: list[str] = [
        "# MySQL 实操练习报告",
        "",
        f"- 生成时间：{now}",
        f"- 题目：{record.get('title') or 'MySQL 实操'}",
        f"- 数据库：{record.get('database') or '—'}",
        f"- 答题文件夹：{record.get('answer_folder') or '—'}",
    ]
    if mode:
        lines.append(f"- 解题模式：`{mode}`")
    if model:
        lines.append(f"- 生成模型：`{model}`")
    if isinstance(apply_result, dict):
        lines.append(f"- 写入结果：{'全部成功' if apply_result.get('ok') else '未完全成功'} · {apply_result.get('message') or ''}")
    if isinstance(verification, dict) and verification.get("checks"):
        v_checks = verification.get("checks") or []
        v_passed = sum(1 for c in v_checks if c.get("ok"))
        lines.append(f"- 回读校验：{'通过' if verification.get('ok') else '未完全通过'}（{v_passed}/{len(v_checks)}）")
    lines += ["", "## 题目任务", ""]
    tasks = record.get("tasks") or []
    if tasks:
        for task in tasks:
            lines.append(f"{task.get('no')}. {str(task.get('text') or '').strip()}")
    else:
        lines.append(str(record.get("stem") or "").strip())
    if steps:
        lines += ["", "## 可执行步骤", ""]
        for step in steps:
            no = int(step.get("no") or 0)
            title = str(step.get("title") or f"第 {no} 题")
            lines.append(f"### 第 {no} 题 · {title}")
            for stmt in step.get("sql") or []:
                lines += ["", "```sql", str(stmt).strip(), "```"]
            if step.get("file"):
                lines += ["", f"答案文件 `{step['file']}`：", "```", str(step.get("content") or "").rstrip(), "```"]
            lines.append("")
    if markdown:
        lines += ["", "## 解析说明", "", str(markdown).strip()]
    if isinstance(verification, dict) and verification.get("checks"):
        lines += ["", "## 回读校验明细", ""]
        for c in verification.get("checks") or []:
            mark = "[√]" if c.get("ok") else "[×]"
            detail = f"：{c.get('detail')}" if c.get("detail") else ""
            lines.append(f"- {mark} {c.get('name')}{detail}")
    if isinstance(apply_result, dict) and apply_result.get("results"):
        lines += ["", "## 写入结果明细", ""]
        for r in apply_result.get("results") or []:
            lines.append(
                f"- 第 {r.get('no')} 题 · {r.get('title')}：{'成功' if r.get('ok') else '失败'} · {r.get('detail') or ''}"
            )
    return "\n".join(lines).rstrip() + "\n"
