"""Markdown practice report generation."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from .normalize import norm, option_body, valid_choice

STATUS_TEXT = {
    "ok": "已校验",
    "ok_already_selected": "已校验（原已选中）",
    "mismatch": "不一致",
    "mismatch_prior": "不一致（历史映射）",
    "missing_file": "文件缺失",
    "option_not_found": "选项未找到",
    "unverified_no_write": "无写入待确认",
    "not_attempted": "未作答",
    "missing_answer": "缺答案",
}

SOURCE_TEXT = {"bank": "题库", "ai": "AI", "ai-cache": "AI 缓存"}


def build_report(
    *,
    title: str,
    scan: list[dict[str, Any]],
    answers_doc: dict[str, Any],
    verify_result: dict[str, Any] | None = None,
    meta: dict[str, Any] | None = None,
) -> str:
    meta = meta or {}
    valid_items = sorted([it for it in scan if valid_choice(it)], key=lambda x: int(x["q"]))
    items_by_q = {int(it["q"]): it for it in answers_doc.get("items") or [] if it.get("q") is not None}
    expected = answers_doc.get("answers") or {}
    vstatus = {int(s["q"]): s for s in (verify_result or {}).get("statuses") or []}
    lines: list[str] = []
    lines.append(f"# {title}")
    lines.append("")
    lines.append(f"- 生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    if meta.get("run_id"):
        lines.append(f"- 运行编号：`{meta['run_id']}`")
    if meta.get("mode"):
        lines.append(f"- 解题模式：`{meta['mode']}`")
    lines.append(f"- 题目数：{len(valid_items)}（单选）")
    if answers_doc.get("stats"):
        st = answers_doc["stats"]
        lines.append(f"- 解题来源：题库 {st.get('bank', 0)} 题，AI {st.get('ai', 0)} 题，未解 {st.get('unsolved', 0)} 题")
    if verify_result:
        lines.append(f"- 落盘校验：{verify_result.get('message', '')}（{verify_result.get('verified', 0)}/{verify_result.get('total', len(valid_items))}）")
        if verify_result.get("approximate"):
            lines.append("- 注意：本次没有点击映射日志，校验为按写入时间排序的近似结果。")
    lines.append("")

    # Quick answer table, 5 questions per row.
    lines.append("## 速记表")
    lines.append("")
    cols = 5
    lines.append("| " + " | ".join(["题", "答"] * cols) + " |")
    lines.append("|" + " --- | --- |" * cols)
    for i in range(0, len(valid_items), cols):
        row: list[str] = []
        for c in range(cols):
            idx = i + c
            if idx < len(valid_items):
                q = int(valid_items[idx]["q"])
                row += [str(q), str(expected.get(str(q)) or "?")]
            else:
                row += ["", ""]
        lines.append("| " + " | ".join(row) + " |")
    lines.append("")
    lines.append("## 逐题解析")
    lines.append("")
    for it in valid_items:
        q = int(it["q"])
        ans = str(expected.get(str(q)) or "").strip().upper() or "?"
        item = items_by_q.get(q, {})
        pick = norm(item.get("pick") or "")
        tags: list[str] = []
        src = item.get("source") or ""
        if src:
            tags.append(SOURCE_TEXT.get(src, src))
        if q in vstatus:
            tags.append(STATUS_TEXT.get(vstatus[q]["status"], vstatus[q]["status"]))
        suffix = ("  `" + " · ".join(tags) + "`") if tags else ""
        lines.append(f"### Q{q} → **{ans}**{suffix}")
        lines.append("")
        lines.append(f"> {str(it.get('text') or '').strip()}")
        lines.append("")
        for opt in it.get("options") or []:
            is_pick = bool(pick) and norm(option_body(opt)) == pick
            if is_pick:
                lines.append(f"- **{opt}** ✅")
            else:
                lines.append(f"- {opt}")
        lines.append("")
        explain = str(item.get("explanation") or "").strip()
        memo = str(item.get("mnemonic") or "").strip()
        if explain:
            lines.append(f"**解析**：{explain}")
            lines.append("")
        if memo:
            lines.append(f"**秒记**：{memo}")
            lines.append("")
        if not explain and not memo:
            lines.append("**解析**：（暂无解析，可在题库中补充或重新调用 AI）")
            lines.append("")
        if q in vstatus and vstatus[q].get("message") and vstatus[q]["status"] not in {"ok"}:
            lines.append(f"> 校验说明：{vstatus[q]['message']}")
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"

