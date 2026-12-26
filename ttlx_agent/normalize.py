"""Text normalisation shared by the question bank, solver and automation.

The rules intentionally mirror the proven PowerShell helper: the client renders
the same stem with different spacing / bracket widths between scans, so all
lookups compare normalised text instead of raw UI strings.
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher

_WS = re.compile(r"\s+")
_OPTION_PREFIX = re.compile(r"^\s*([A-DＡ-Ｄ])\s*[.．、:：]\s*")
_BRACKETS = re.compile(r"[（）()【】\[\]〔〕\u3000]")
_QUOTES = re.compile(r"[\u201c\u201d\"\u2018\u2019']")


def norm(text: str | None) -> str:
    """Normalise a stem or option the same way for stored and live text."""
    if not text:
        return ""
    t = _WS.sub("", str(text))
    t = _OPTION_PREFIX.sub("", t)
    t = _BRACKETS.sub("", t)
    t = _QUOTES.sub("", t)
    return t


def stem_key(text: str | None) -> str:
    """Case-insensitive key for a question stem."""
    return norm(text).casefold()


def split_option(text: str | None) -> tuple[str, str]:
    """Return ``(letter, body)`` for an option rendered as ``A. body``."""
    if not text:
        return "", ""
    m = _OPTION_PREFIX.match(str(text))
    if not m:
        return "", str(text).strip()
    letter = m.group(1).translate(str.maketrans("ＡＢＣＤ", "ABCD"))
    return letter, str(text)[m.end():].strip()


def option_body(text: str | None) -> str:
    return split_option(text)[1]


def is_option_text(text: str | None) -> bool:
    return bool(text) and bool(re.match(r"^[A-DＡ-Ｄ][.．、]", str(text).strip()))


def valid_choice(item: dict) -> bool:
    """A scannable single-choice question: at least A-D present."""
    return (
        isinstance(item, dict)
        and len(item.get("options") or []) >= 4
        and bool(str(item.get("text") or "").strip())
        and str(item.get("text")) not in {"NUMBER_NOT_FOUND", "NO_FOCUS", "NOT_CHOICE"}
    )


def fuzzy_ratio(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b).ratio()

