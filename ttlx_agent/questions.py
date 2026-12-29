"""Flat, question-centric bank shared by choice questions and WLKS MySQL tasks."""

from __future__ import annotations

import copy
import hashlib
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from .normalize import norm, option_body, stem_key
from .paths import data_dir


AI_SOURCE_LABEL = "AI 智能解题"
AI_ORIGIN = "ai"


def questions_file() -> Path:
    return data_dir() / "questions.json"


def _choice_id(stem_key_value: str, pick: str) -> str:
    raw = stem_key_value + "|" + norm(pick)
    return "choice-" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def _practical_signature(item: dict[str, Any]) -> tuple[str, tuple[str, ...]]:
    """Identity of a MySQL practical task: database + normalised task texts.

    The WLKS client may render the same question with different whitespace or
    quote styles between scans, so the raw full-text hash is not stable enough.
    """
    db = str(item.get("database") or "").strip().casefold()
    tasks = item.get("tasks") or []
    # Different WLKS windows render curly vs straight quotes; normalise them.
    quote_map = str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'", "＂": '"', "＇": "'"})
    norm = tuple(re.sub(r"\s+", "", str(t.get("text") or "").translate(quote_map)) for t in tasks)
    return db, norm


def flatten_bank(bank: dict[str, Any]) -> list[dict[str, Any]]:
    """Turn the paper-oriented legacy bank into individual question records.

    Same stem + same correct option text is one question (sources merged);
    same stem with a different option set / correct text stays a separate variant.
    """
    items: dict[str, dict[str, Any]] = {}
    for paper in bank.get("papers") or []:
        if paper.get("kind") == "answers_only":
            continue
        for q in paper.get("questions") or []:
            key = q.get("stem_key") or stem_key(q.get("stem"))
            pick = q.get("pick") or ""
            qid = _choice_id(key, pick)
            item = items.get(qid)
            if item is None:
                item = {
                    "id": qid,
                    "kind": "choice",
                    "type_label": "单选",
                    "title": q.get("stem") or "",
                    "stem": q.get("stem") or "",
                    "stem_key": key,
                    "options": list(q.get("options") or []),
                    "answer": q.get("answer") or "",
                    "pick": pick,
                    "explanation": q.get("explanation") or "",
                    "mnemonic": q.get("mnemonic") or "",
                    "sources": [],
                    "source_ids": [],
                    "tags": [],
                }
                items[qid] = item
            pid = paper.get("id") or ""
            ptitle = paper.get("title") or pid
            if pid not in item["source_ids"]:
                item["source_ids"].append(pid)
                item["sources"].append(ptitle)
            if not item["explanation"] and q.get("explanation"):
                item["explanation"] = q.get("explanation")
                item["mnemonic"] = item["mnemonic"] or q.get("mnemonic") or ""
    return list(items.values())


class QuestionStore:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else questions_file()
        self.data: dict[str, Any] = {"version": 1, "updated_at": None, "items": []}
        self.load()

    def load(self) -> None:
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8-sig"))
                if isinstance(raw, dict) and isinstance(raw.get("items"), list):
                    self.data = raw
            except Exception:
                pass

    def save(self) -> None:
        self.data["updated_at"] = datetime.now().isoformat(timespec="seconds")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    @property
    def items(self) -> list[dict[str, Any]]:
        return list(self.data.get("items") or [])

    def sync_choice_from_bank(self, bank: dict[str, Any]) -> None:
        """Refresh historical choice items without dropping locally learned data.

        Legacy questions are still rebuilt from the old helper artifacts on
        every sync.  MySQL practical questions and AI-answered choice variants
        are user data, so both must survive a rebuild.
        """
        choice = flatten_bank(bank)
        others = [it for it in self.items if it.get("kind") != "choice"]
        learned = [
            copy.deepcopy(it)
            for it in self.items
            if it.get("kind") == "choice" and it.get("origin") == AI_ORIGIN
        ]
        legacy_by_id = {it["id"]: it for it in choice}
        extras: list[dict[str, Any]] = []
        for item in learned:
            target = legacy_by_id.get(str(item.get("id") or ""))
            if target is None:
                extras.append(item)
            else:
                # The historical bank already contains this exact answer.
                # Keep its authoritative record and attach AI provenance.
                self._merge_ai_provenance(target, item)
        # Keep practical questions first so newly collected tasks are easy to find.
        # Learned choice entries follow practical items and precede legacy rows.
        self.data["items"] = others + extras + choice
        self.save()

    @staticmethod
    def _merge_ai_provenance(target: dict[str, Any], incoming: dict[str, Any]) -> bool:
        changed = False
        for field, value in (("sources", AI_SOURCE_LABEL), ("source_ids", AI_ORIGIN)):
            values = list(target.get(field) or [])
            if value not in values:
                values.append(value)
                target[field] = values
                changed = True
        tags = list(target.get("tags") or [])
        for tag in incoming.get("tags") or []:
            if tag not in tags:
                tags.append(tag)
                changed = True
        target["tags"] = tags
        if not target.get("explanation") and incoming.get("explanation"):
            target["explanation"] = incoming["explanation"]
            changed = True
        if not target.get("mnemonic") and incoming.get("mnemonic"):
            target["mnemonic"] = incoming["mnemonic"]
            changed = True
        return changed

    def record_ai_choice(self, stem: str, options: list[str], record: dict[str, Any]) -> tuple[dict[str, Any], str]:
        """Persist an AI-solved single-choice question in the visible bank.

        Returns ``(entry, action)`` where action is ``added``, ``updated``,
        ``enriched`` (merged into an existing historical entry) or ``unchanged``.
        The correct option is stored by normalized option text, not by a letter,
        because the client may shuffle A-D on a later attempt.
        """
        stem_text = str(stem or "").strip()
        if not stem_text:
            raise ValueError("题干为空，不能写入题库")
        opts: list[str] = []
        for option in options or []:
            text = str(option).strip()
            if text:
                opts.append(text)
        if len(opts) < 4:
            raise ValueError("选项不足 4 项，不能写入题库")
        key = stem_key(stem_text)
        if not key:
            raise ValueError("题干规范化后为空，不能写入题库")
        raw_pick = str(record.get("pick") or record.get("option") or "").strip()
        wanted = norm(option_body(raw_pick)) if raw_pick else ""
        idx = -1
        if wanted:
            for i, option in enumerate(opts):
                if norm(option_body(option)) == wanted:
                    idx = i
                    break
        if idx < 0 and not wanted:
            # AI's stored letter is only used when the option text matches the
            # live list; never trust an old letter after a shuffle.
            letter = str(record.get("answer") or "").strip().upper()[:1]
            if len(letter) == 1 and "A" <= letter <= "D":
                candidate = ord(letter) - 65
                if 0 <= candidate < len(opts) and norm(option_body(opts[candidate])):
                    idx = candidate
        if idx < 0 or not wanted:
            raise ValueError("AI 答案无法对应到有效选项，不能写入题库")
        pick = option_body(opts[idx])
        answer = chr(65 + idx)
        qid = _choice_id(key, pick)
        confidence: float | None = None
        try:
            if record.get("confidence") is not None:
                confidence = float(record["confidence"])
        except (TypeError, ValueError):
            confidence = None
        fresh: dict[str, Any] = {
            "id": qid,
            "kind": "choice",
            "type_label": "单选",
            "title": stem_text,
            "stem": stem_text,
            "stem_key": key,
            "options": opts,
            "answer": answer,
            "pick": pick,
            "explanation": str(record.get("explanation") or "").strip(),
            "mnemonic": str(record.get("mnemonic") or "").strip(),
            "sources": [AI_SOURCE_LABEL],
            "source_ids": [AI_ORIGIN],
            "tags": ["AI 补充"],
            "origin": AI_ORIGIN,
            "model": str(record.get("model") or "").strip(),
            "confidence": confidence,
            "ai_solved_at": str(record.get("solved_at") or ""),
            "ai_latency_ms": record.get("latency_ms"),
        }
        now = datetime.now().isoformat(timespec="seconds")
        existing_items = self.items
        existing = next((it for it in existing_items if it.get("id") == qid), None)
        if existing is None:
            fresh["first_learned_at"] = now
            fresh["learned_at"] = now
            rest = [it for it in existing_items if it.get("id") != qid]
            insert_at = next((i for i, it in enumerate(rest) if it.get("kind") == "choice"), len(rest))
            rest.insert(insert_at, fresh)
            self.data["items"] = rest
            self.save()
            return copy.deepcopy(fresh), "added"
        if existing.get("origin") != AI_ORIGIN:
            changed = self._merge_ai_provenance(existing, fresh)
            if changed:
                self.save()
            return copy.deepcopy(existing), "enriched" if changed else "unchanged"
        merged = copy.deepcopy(existing)
        merged.update(fresh)
        merged["id"] = qid
        merged["first_learned_at"] = existing.get("first_learned_at") or existing.get("learned_at") or now
        merged["sources"] = list(dict.fromkeys(list(existing.get("sources") or []) + fresh["sources"]))
        merged["source_ids"] = list(dict.fromkeys(list(existing.get("source_ids") or []) + fresh["source_ids"]))
        merged["tags"] = list(dict.fromkeys(list(existing.get("tags") or []) + fresh["tags"]))
        changed = any(existing.get(field) != merged.get(field) for field in fresh)
        if not changed:
            return copy.deepcopy(existing), "unchanged"
        merged["learned_at"] = now
        self.data["items"] = [merged if it.get("id") == qid else it for it in existing_items]
        self.save()
        return copy.deepcopy(merged), "updated"

    def lookup_choice(self, stem: str, options: list[str]) -> dict[str, Any] | None:
        """Find a locally learned AI answer, remapping the pick to live options."""
        key = stem_key(stem)
        if not key or not options:
            return None
        live = [(i, norm(option_body(opt))) for i, opt in enumerate(options)]
        for item in self.items:
            if item.get("kind") != "choice" or item.get("origin") != AI_ORIGIN or item.get("stem_key") != key:
                continue
            target = norm(item.get("pick"))
            if not target:
                continue
            for i, body in live:
                if body == target:
                    out = copy.deepcopy(item)
                    out["answer"] = chr(65 + i)
                    out["pick"] = option_body(options[i])
                    out["option"] = options[i]
                    out["match"] = "learned-exact"
                    out["score"] = 1.0
                    return out
        return None

    def upsert(self, item: dict[str, Any]) -> dict[str, Any]:
        if item.get("kind") == "mysql_practical":
            sig = _practical_signature(item)
            existing_items = self.items
            for existing in existing_items:
                if existing.get("kind") == "mysql_practical" and _practical_signature(existing) == sig:
                    merged = dict(item)
                    merged["id"] = existing.get("id")
                    merged["sources"] = list(dict.fromkeys((existing.get("sources") or []) + (item.get("sources") or [])))
                    if existing.get("collected_at") and not merged.get("first_collected_at"):
                        merged["first_collected_at"] = existing.get("first_collected_at") or existing.get("collected_at")
                    # A re-read of the same practical question supplies fresh
                    # stem/tasks but not the saved answer.  Keep the cached
                    # AI solution (markdown + executable steps) for offline
                    # reuse, just like a choice question keeps its answer.
                    if merged.get("mysql_answer") is None and existing.get("mysql_answer") is not None:
                        merged["mysql_answer"] = existing.get("mysql_answer")
                    # A re-collected question is the most recent one: move it
                    # to the front instead of leaving it buried at its old
                    # index (which made status inspect an older, unrelated
                    # practical question's database).
                    rest = [merged] + [x for x in existing_items if x.get("id") != merged["id"]]
                    self.data["items"] = rest
                    self.save()
                    return merged
        items = [it for it in self.items if it.get("id") != item.get("id")]
        items.insert(0, item)
        self.data["items"] = items
        self.save()
        return item

    def get(self, qid: str) -> dict[str, Any] | None:
        for it in self.items:
            if it.get("id") == qid:
                return it
        return None

    def stats(self) -> dict[str, Any]:
        items = self.items
        choice = [it for it in items if it.get("kind") == "choice"]
        practical = [it for it in items if it.get("kind") == "mysql_practical"]
        explained = sum(1 for it in choice if it.get("explanation"))
        return {
            "total": len(items),
            "choice": len(choice),
            "mysql_practical": len(practical),
            "mysql_answered": sum(
                1 for it in practical
                if it.get("guide_available")
                or isinstance(it.get("mysql_answer"), dict)
                and it["mysql_answer"].get("plan_ready")
                and it["mysql_answer"].get("steps")
            ),
            "explained": explained,
            "unique_stems": len({it.get("stem_key") for it in choice if it.get("stem_key")}),
            "ai_learned": sum(1 for it in choice if it.get("origin") == AI_ORIGIN),
        }
