"""Filesystem locations used by the agent.

Everything is resolved relative to the project root so the app can be moved
as a folder (the Rust launcher in ``bin/`` relies on the same layout).
"""

from __future__ import annotations

import os
from pathlib import Path


def project_root() -> Path:
    env = os.environ.get("TTLX_HOME")
    if env:
        return Path(env).expanduser().resolve()
    return Path(__file__).resolve().parent.parent


def legacy_dir() -> Path:
    env = os.environ.get("TTLX_LEGACY_DIR")
    if env:
        return Path(env).expanduser().resolve()
    # Legacy import is explicit opt-in: never scan a sibling directory that may
    # contain someone else's historical question bank.  Set TTLX_LEGACY_DIR to
    # import an old helper folder, or use this local directory inside the project.
    return project_root() / "legacy"


def data_dir() -> Path:
    env = os.environ.get("TTLX_DATA_DIR")
    p = Path(env).expanduser().resolve() if env else project_root() / "data"
    p.mkdir(parents=True, exist_ok=True)
    return p


def runs_dir() -> Path:
    p = project_root() / "runs"
    p.mkdir(parents=True, exist_ok=True)
    return p


def bank_file() -> Path:
    return data_dir() / "bank.json"


def config_file() -> Path:
    return data_dir() / "config.json"


def ai_cache_file() -> Path:
    return data_dir() / "ai_cache.json"
