"""Verification of persisted answers against the expected answer sheet."""

from __future__ import annotations

from typing import Any

from .normalize import option_body, stem_key, valid_choice
from .saved_answers import SavedRecord

OK_STATES = {"ok", "ok_already_selected"}


def verify_with_log(
    scan: list[dict[str, Any]],
    answers_doc: dict[str, Any],
    answer_result: dict[str, Any] | None,
    saved: dict[str, SavedRecord],
    *,
    prior_mapping: dict[str, str] | None = None,
    paper_dir: str = "",
    saved_error: str = "",
) -> dict[str, Any]:
    """Verify each scanned choice question using the real click->file mapping."""
    expected: dict[str, str] = answers_doc.get("answers") or {}
    valid_items = sorted([it for it in scan if valid_choice(it)], key=lambda x: int(x["q"]))
    entries = (answer_result or {}).get("entries") or []
    by_q: dict[int, dict[str, Any]] = {}
    for e in entries:
        if e.get("q") is not None and e.get("status") in {"CLICKED", "OPTION_NOT_FOUND"}:
            by_q[int(e["q"])] = e
    prior = prior_mapping or {}
    statuses: list[dict[str, Any]] = []
    for it in valid_items:
        q = int(it["q"])
        exp = str(expected.get(str(q)) or "").strip().upper()
        rec: dict[str, Any] = {"q": q, "expected": exp, "actual": "", "file": "", "status": "unknown", "message": ""}
        if len(exp) != 1 or not ("A" <= exp <= "Z"):
            rec.update(status="missing_answer", message="没有该题的答案")
            statuses.append(rec)
            continue
        e = by_q.get(q)
        if e is None:
            # Could be an aborted run or a question never reached.
            rec.update(status="not_attempted", message="本次运行没有该题的点击记录")
            statuses.append(rec)
            continue
        if e.get("status") == "OPTION_NOT_FOUND":
            rec.update(status="option_not_found", message="界面上没有找到答案对应的选项文本")
            statuses.append(rec)
            continue
        file = str(e.get("file") or "")
        if file:
            rec["file"] = file
            s = saved.get(file)
            if s is None:
                rec.update(status="missing_file", message="落盘目录中找不到该题文件或无法解码")
            else:
                rec["actual"] = s.answer
                if s.answer == exp:
                    rec.update(status="ok", message="落盘答案与期望一致")
                else:
                    rec.update(status="mismatch", message="落盘答案与期望不一致")
            statuses.append(rec)
            continue
        # No file write: normally the client already had this answer selected.
        prev_file = prior.get(stem_key(it.get("text")))
        if prev_file and prev_file in saved:
            s = saved[prev_file]
            rec["file"] = prev_file
            rec["actual"] = s.answer
            if s.answer == exp:
                rec.update(status="ok_already_selected", message="无新写入；按历史映射回读，原先已是该答案")
            else:
                rec.update(status="mismatch_prior", message="无新写入；历史映射文件中的答案与期望不一致")
        else:
            rec.update(status="unverified_no_write", message="点击后无落盘变化，且没有历史映射可回读（通常表示原本已选该答案）")
        statuses.append(rec)
    counts: dict[str, int] = {}
    for s in statuses:
        counts[s["status"]] = counts.get(s["status"], 0) + 1
    verified = sum(counts.get(k, 0) for k in OK_STATES)
    total = len(valid_items)
    all_ok = total > 0 and verified == total
    return {
        "ok": all_ok,
        "approximate": False,
        "total": total,
        "verified": verified,
        "counts": counts,
        "statuses": statuses,
        "saved_count": len(saved),
        "paper_dir": paper_dir,
        "saved_error": saved_error,
        "message": (
            "全部一致，落盘校验通过" if all_ok
            else "已点击全部题目，但未能回读到落盘答案，无法校验（请以客户端界面为准）"
            if counts.get("unverified_no_write") == total and total > 0
            else f"校验未完全通过：{verified}/{total} 题已确认一致"
        ),
    }


def verify_approximate(
    scan: list[dict[str, Any]],
    answers_doc: dict[str, Any],
    saved: dict[str, SavedRecord],
    *,
    paper_dir: str = "",
) -> dict[str, Any]:
    """No click log available: compare the answer sequence ordered by write time."""
    valid_items = sorted([it for it in scan if valid_choice(it)], key=lambda x: int(x["q"]))
    expected: dict[str, str] = answers_doc.get("answers") or {}
    exp_seq = [str(expected.get(str(it["q"])) or "").strip().upper() for it in valid_items]
    records = sorted(saved.values(), key=lambda r: r.ticks)
    act_seq = [r.answer for r in records]
    statuses: list[dict[str, Any]] = []
    for i, it in enumerate(valid_items):
        q = int(it["q"])
        exp = exp_seq[i]
        actual = act_seq[i] if i < len(act_seq) else ""
        ok = bool(exp) and actual == exp
        statuses.append({
            "q": q, "expected": exp, "actual": actual,
            "file": records[i].name if i < len(records) else "",
            "status": "ok" if ok else ("missing_answer" if not exp else "mismatch"),
            "message": "按写入时间顺序近似校验" + ("一致" if ok else "不一致"),
        })
    verified = sum(1 for s in statuses if s["status"] == "ok")
    total = len(valid_items)
    all_ok = total > 0 and verified == total and len(act_seq) == len(exp_seq)
    counts: dict[str, int] = {}
    for s in statuses:
        counts[s["status"]] = counts.get(s["status"], 0) + 1
    return {
        "ok": all_ok,
        "approximate": True,
        "total": total,
        "verified": verified,
        "counts": counts,
        "statuses": statuses,
        "saved_count": len(saved),
        "paper_dir": paper_dir,
        "saved_error": "",
        "message": "没有找到点击映射日志，已退回按落盘时间顺序近似校验（结果仅供参考）",
    }
