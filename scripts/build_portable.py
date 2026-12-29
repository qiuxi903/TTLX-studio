#!/usr/bin/env python3
"""Assemble the self-contained Windows x64 TTLX Studio portable release.

The portable archive contains the built Rust frontend, the bundled Python
agent (with comtypes / PyMySQL already vendored), and CPython's official
``embed-amd64`` runtime under ``python/``.  The Rust launcher checks
``<root>/python/python.exe`` before any system Python, so a clean Windows
machine needs neither Python nor pip nor a test checkout.

Only the Python standard library is used.  Nothing from the developer's
``data/`` or ``runs/`` directories is copied.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path


REPO = Path(__file__).resolve().parent.parent
PYTHON_EMBED_SHA256 = "4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3"
PYTHON_VERSION = "3.12.10"
COPY_DIRS = ("ttlx_agent", "rust-ui", "tests", "docs", "scripts")
COPY_FILES = ("README.md", "CHANGELOG.md", "LICENSE", "pyproject.toml", "requirements.txt", "requirements-dev.txt", ".gitignore")
IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".venv", "venv", "target")
PORTABLE_README = """TTLX Studio {version} · Windows x64 便携版
================================================

这个包已经内置 Python {python_version} 运行时、TTLX Agent 和所需依赖，
干净电脑不需要另外安装 Python，也不需要执行 pip install 或准备测试环境。

使用方法
1. 将整个 ZIP 解压到一个可写目录（例如 D:\\TTLX-Studio），保留全部文件和子目录。
2. 双击运行 bin\\ttlx-studio.exe。
3. 确认总览页显示“Python Agent 在线”；版本页应显示 Python {python_version}。

注意
- 不要直接在压缩包里运行，也不要只复制 ttlx-studio.exe 或 python 目录的一部分。
- 请勿放在 Program Files 等受保护目录；便携版会在程序目录的 data\\ 保存配置、
  题库和 AI 缓存，在 runs\\ 保存练习记录。
- 这个公开发行包不附带任何个人题库、运行历史、缓存或 API Key。首次启动会建立
  空题库；需要在自己的电脑之间迁移时，请另行复制经过确认的 data\\ 数据。
- AI 解题需要在本机的“设置”页填写自己的接口与 API Key。MySQL 实操需要本地有
  对应的练习 MySQL；读取题目 / 题库浏览在无网络环境下也可使用。
- 如解压后仍有问题，请保留整个文件夹，并反馈总览页的红色报错文字和 data\\bridge.log。

内置 Python: {python_version}（官方 embed-amd64）
Python 运行时 ZIP SHA-256: {python_zip_sha256}
"""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_version() -> str:
    text = (REPO / "ttlx_agent" / "__init__.py").read_text(encoding="utf-8")
    match = re.search(r'^__version__\s*=\s*"([^"]+)"', text, re.MULTILINE)
    if not match:
        raise RuntimeError("cannot read __version__ from ttlx_agent/__init__.py")
    return match.group(1)


def _safe_extract(archive: Path, destination: Path) -> None:
    with zipfile.ZipFile(archive) as bundle:
        bad = bundle.testzip()
        if bad:
            raise RuntimeError(f"Python runtime ZIP is corrupt: {bad}")
        root = destination.resolve()
        for info in bundle.infolist():
            target = (root / info.filename).resolve()
            if target != root and root not in target.parents:
                raise RuntimeError(f"unsafe member in Python runtime ZIP: {info.filename!r}")
        bundle.extractall(root)


def configure_pth(runtime_dir: Path) -> Path:
    """Let the embedded interpreter import the sibling ttlx_agent package."""
    pths = sorted(runtime_dir.glob("python*._pth"))
    if len(pths) != 1:
        raise RuntimeError(f"expected one python*._pth in embedded runtime, found {len(pths)}")
    pth = pths[0]
    raw = pth.read_text(encoding="utf-8-sig")
    lines = raw.splitlines()
    if ".." not in [line.strip() for line in lines]:
        dot = next((i for i, line in enumerate(lines) if line.strip() == "."), None)
        if dot is None:
            lines.append("..")
        else:
            lines.insert(dot, "..")
    # newline="" keeps exactly one CRLF per line (write_text would otherwise
    # expand "\n" on Windows a second time and create blank lines).
    pth.write_text("\r\n".join(lines) + "\r\n", encoding="utf-8", newline="")
    return pth


def _copy_release_tree(stage: Path, version: str) -> Path:
    root_name = f"TTLX-Studio-v{version}-windows-x64-portable"
    root = stage / root_name
    root.mkdir(parents=True)
    for name in COPY_DIRS:
        source = REPO / name
        if not source.is_dir():
            continue
        shutil.copytree(source, root / name, ignore=IGNORE)
    for name in COPY_FILES:
        source = REPO / name
        if source.is_file():
            shutil.copy2(source, root / name)
    (root / "bin").mkdir()
    exe = REPO / "bin" / "ttlx-studio.exe"
    if not exe.is_file():
        raise RuntimeError(f"missing built frontend: {exe}")
    shutil.copy2(exe, root / "bin" / exe.name)
    (root / "data").mkdir()
    shutil.copy2(REPO / "data" / "README.md", root / "data" / "README.md")
    # Never ship developer/user data even if someone accidentally places it in the repo.
    for forbidden in ("data/config.json", "data/questions.json", "data/bank.json", "data/ai_cache.json", "data/bridge.log", "runs"):
        if (root / forbidden).exists():
            raise RuntimeError(f"refusing to package private runtime data: {forbidden}")
    return root


def build(embed_zip: Path, output: Path, *, expected_sha: str = PYTHON_EMBED_SHA256) -> dict[str, object]:
    embed_zip = embed_zip.resolve()
    output = output.resolve()
    actual_sha = _sha256(embed_zip)
    if expected_sha and actual_sha.casefold() != expected_sha.casefold():
        raise RuntimeError(f"Python runtime SHA-256 mismatch: expected {expected_sha}, got {actual_sha}")
    version = _read_version()
    with tempfile.TemporaryDirectory(prefix="ttlx-portable-build-") as tmp:
        stage = Path(tmp)
        root = _copy_release_tree(stage, version)
        runtime = root / "python"
        _safe_extract(embed_zip, runtime)
        pth = configure_pth(runtime)
        if not (runtime / "python.exe").is_file():
            raise RuntimeError("embed ZIP did not contain python.exe at its root")
        # Smoke-check that the configured embedded runtime sees the project package
        # without relying on PYTHONPATH or site-packages.
        import subprocess
        probe = subprocess.run(
            [str(runtime / "python.exe"), "-B", "-S", "-c", "import ttlx_agent, comtypes, pymysql; print(ttlx_agent.__version__)"],
            cwd=root, env={"SYSTEMROOT": r"C:\Windows", "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"},
            capture_output=True, text=True, timeout=30,
        )
        if probe.returncode != 0 or probe.stdout.strip() != version:
            raise RuntimeError(f"embedded Python import probe failed: rc={probe.returncode} {probe.stdout!r} {probe.stderr!r}")
        (root / "README-PORTABLE.txt").write_text(
            PORTABLE_README.format(version=version, python_version=PYTHON_VERSION, python_zip_sha256=actual_sha),
            encoding="utf-8-sig",
        )
        files = sorted(p for p in root.rglob("*") if p.is_file())
        manifest = {
            "product": "TTLX Studio",
            "version": version,
            "platform": "windows-x64",
            "python_embedded": PYTHON_VERSION,
            "python_embed_zip_sha256": actual_sha,
            "python_pth": str(pth.relative_to(root)).replace("\\", "/"),
            "files": {
                str(p.relative_to(root)).replace("\\", "/"): {"sha256": _sha256(p), "size": p.stat().st_size}
                for p in files
            },
        }
        manifest_path = root / "PORTABLE-MANIFEST.json"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        files = sorted(p for p in root.rglob("*") if p.is_file())
        output.parent.mkdir(parents=True, exist_ok=True)
        handle, tmp_zip = tempfile.mkstemp(prefix="ttlx-portable-", suffix=".zip", dir=output.parent)
        import os
        os.close(handle)
        try:
            with zipfile.ZipFile(tmp_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
                for path in files:
                    arcname = str(path.relative_to(stage)).replace("\\", "/")
                    archive.write(path, arcname)
            os.replace(tmp_zip, output)
        finally:
            if os.path.exists(tmp_zip):
                os.unlink(tmp_zip)
        result = {
            "version": version, "python_version": PYTHON_VERSION,
            "python_embed_zip_sha256": actual_sha,
            "output": str(output), "bytes": output.stat().st_size, "sha256": _sha256(output),
            "files": len(files),
        }
        return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--python-embed-zip", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--expect-python-sha256", default=PYTHON_EMBED_SHA256)
    args = parser.parse_args(argv)
    result = build(args.python_embed_zip, args.output, expected_sha=args.expect_python_sha256)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
