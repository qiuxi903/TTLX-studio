"""Read answers persisted by the TTLX client (legacy .NET BinaryFormatter files)."""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class SavedAnswerError(RuntimeError):
    pass


@dataclass
class SavedRecord:
    name: str
    answer: str
    ticks: int


def find_model_dll(install_dir: str | Path | None = None) -> Path | None:
    candidates: list[Path] = []
    if install_dir:
        candidates.append(Path(install_dir) / "TTLX.Model.dll")
    for base in (Path(r"C:\Program Files (x86)"), Path(r"C:\Program Files")):
        try:
            if base.is_dir():
                for d in base.iterdir():
                    if d.is_dir():
                        candidates.append(d / "TTLX.Model.dll")
        except OSError:
            continue
    for c in candidates:
        if c.is_file():
            return c
    return None


def find_ps32() -> Path:
    candidates = [
        Path(os.environ.get("WINDIR", r"C:\Windows")) / "SysWOW64" / "WindowsPowerShell" / "v1.0" / "powershell.exe",
        Path(r"C:\Windows\SysWOW64\WindowsPowerShell\v1.0\powershell.exe"),
    ]
    for c in candidates:
        if c.is_file():
            return c
    raise SavedAnswerError("找不到 32 位 Windows PowerShell（SysWOW64），无法读取客户端落盘答案")


class SavedAnswerReader:
    def __init__(self, install_dir: str | Path | None = None, model_path: str | Path | None = None, timeout: float = 60.0):
        self.install_dir = install_dir
        self.model_path = Path(model_path) if model_path else find_model_dll(install_dir)
        self.timeout = timeout
        self.script = Path(__file__).resolve().parent / "assets" / "read_answers32.ps1"

    def available(self) -> tuple[bool, str]:
        if not self.script.is_file():
            return False, f"缺少读取脚本: {self.script}"
        if not self.model_path or not Path(self.model_path).is_file():
            return False, "找不到 TTLX.Model.dll"
        try:
            find_ps32()
        except SavedAnswerError as exc:
            return False, str(exc)
        return True, "ok"

    def read_dir(self, directory: str | Path) -> dict[str, SavedRecord]:
        d = Path(directory)
        if not d.is_dir():
            raise SavedAnswerError(f"落盘目录不存在: {d}")
        if not self.model_path or not Path(self.model_path).is_file():
            raise SavedAnswerError("找不到 TTLX.Model.dll，无法解码落盘答案")
        ps = find_ps32()
        cmd = [
            str(ps), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
            "-File", str(self.script), "-ModelPath", str(self.model_path), "-AnswerDir", str(d),
        ]
        creationflags = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW
        try:
            cp = subprocess.run(cmd, capture_output=True, timeout=self.timeout, creationflags=creationflags)
        except subprocess.TimeoutExpired as exc:
            raise SavedAnswerError(f"读取落盘答案超时（{self.timeout:.0f}s）") from exc
        except OSError as exc:
            raise SavedAnswerError(f"启动 32 位 PowerShell 失败: {exc}") from exc
        out = cp.stdout.decode("utf-8", errors="replace")
        err = cp.stderr.decode("utf-8", errors="replace").strip()
        if cp.returncode != 0 and "LOAD_FAIL" in err:
            raise SavedAnswerError(f"加载 TTLX.Model.dll 失败: {err[:300]}")
        if cp.returncode != 0 and not out.strip():
            raise SavedAnswerError(f"读取落盘答案失败（退出码 {cp.returncode}）: {err[:300]}")
        result: dict[str, SavedRecord] = {}
        for line in out.splitlines():
            parts = line.split("\t")
            if len(parts) < 3:
                continue
            name, answer, ticks = parts[0].strip(), parts[1].strip(), parts[2].strip()
            if not name:
                continue
            try:
                t = int(ticks)
            except ValueError:
                t = 0
            result[name] = SavedRecord(name=name, answer=answer.upper(), ticks=t)
        return result


def saved_as_dict(records: dict[str, SavedRecord]) -> dict[str, Any]:
    return {k: {"answer": v.answer, "ticks": v.ticks} for k, v in records.items()}

