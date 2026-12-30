"""Command line interface for TTLX Studio's Python agent (also usable headless)."""

from __future__ import annotations

import argparse
import json
import sys
import time
from typing import Any

from . import __version__
from .agent import Agent, AgentError
from .ai import AIError
from .automation import AnswerError, AutomationError, CancelledError
from .paths import project_root


def _setup_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def _printer(event: str, data: dict[str, Any]) -> None:
    err = sys.stderr
    if event == "scan_progress":
        status = data.get("status")
        if status == "OK":
            print(f"[扫描] {data.get('q')}/{data.get('total')}  {data.get('text', '')[:46]}", file=err)
        elif status == "UNSETTLED":
            print(f"[扫描] {data.get('q')}/{data.get('total')}  界面未稳定（选项 {data.get('options_count')} 个）", file=err)
        else:
            print(f"[扫描] {data.get('q')}/{data.get('total')}  {status}", file=err)
    elif event == "solve_progress":
        if data.get("status") == "solved":
            src = {"bank": "题库", "ai": "AI", "ai-cache": "AI缓存"}.get(str(data.get("source")), str(data.get("source")))
            print(f"[解题] {data.get('q')}/{data.get('total')}  {data.get('answer')} · {src} · {data.get('pick')}", file=err)
        else:
            print(f"[解题] {data.get('q')}/{data.get('total')}  未解出：{data.get('reason')}", file=err)
    elif event == "answer_progress":
        if data.get("event") == "at_first":
            print(f"[作答] 落盘目录 {data.get('paper_dir')}；归位第1题: {'成功' if data.get('ok') else '失败'}", file=err)
        elif data.get("event") == "clicked":
            f = data.get("file") or "无新写入"
            print(f"[作答] {data.get('handled')}/{data.get('total')}  {data.get('letter')} · {data.get('option')} · {f}", file=err)
        elif data.get("event") == "option_not_found":
            print(f"[作答] 选项未找到：期望 {data.get('pick')}", file=err)
        elif data.get("event") == "unknown":
            print(f"[作答] 未知题干，跳过：{data.get('stem', '')[:50]}", file=err)
    elif event == "stage":
        stage = {"scan": "扫描", "solve": "解题", "answer": "作答"}.get(str(data.get("stage")), str(data.get("stage")))
        st = {"started": "开始", "finished": "完成"}.get(str(data.get("status")), str(data.get("status")))
        print(f"[{stage}] {st}", file=err)
    elif event == "verify_result":
        print(f"[校验] {data.get('message')}", file=err)
    elif event == "report_ready":
        print(f"[报告] {data.get('path')}", file=err)
    elif event == "run_finished":
        print(f"[结束] {data.get('status')} · {data.get('message', '')}", file=err)


def _out(obj: Any, as_json: bool = False) -> None:
    if as_json:
        print(json.dumps(obj, ensure_ascii=False, indent=1))
        return
    if isinstance(obj, str):
        print(obj)
        return
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, (dict, list)):
                print(f"{k}: {json.dumps(v, ensure_ascii=False)[:400]}")
            else:
                print(f"{k}: {v}")
        return
    print(obj)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="ttlx-agent", description="TTLX Studio Python agent：题库 + AI 解题 + UI 自动化")
    p.add_argument("--version", action="version", version=f"ttlx-agent {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("bridge", help="启动供 Rust UI 调用的 JSONL 桥（内部使用）")
    sub.add_parser("status", help="环境与客户端状态")
    b = sub.add_parser("bank", help="查看/重建题库")
    b.add_argument("--rebuild", action="store_true", help="从历史练习目录重新构建题库")
    b.add_argument("--json", action="store_true")
    b.add_argument("--full", action="store_true", help="连同题目一起输出（JSON）")
    r = sub.add_parser("runs", help="列出历史运行")
    r.add_argument("--json", action="store_true")
    s = sub.add_parser("scan", help="驱动客户端扫描题目")
    s.add_argument("--total", type=int, default=None)
    so = sub.add_parser("solve", help="用题库 + AI 解题（不点击客户端）")
    so.add_argument("--run", default=None)
    so.add_argument("--mode", choices=["bank_first", "bank_only", "ai_only"], default=None)
    so.add_argument("--no-cache", action="store_true")
    an = sub.add_parser("answer", help="把答案写入客户端")
    an.add_argument("--run", default=None)
    an.add_argument("--answers", default=None)
    an.add_argument("--allow-partial", action="store_true")
    an.add_argument("--paper-dir", default=None)
    v = sub.add_parser("verify", help="回读落盘文件校验答案")
    v.add_argument("--run", default=None)
    rp = sub.add_parser("report", help="生成 Markdown 练习报告")
    rp.add_argument("--run", default=None)
    rp.add_argument("--json", action="store_true")
    rn = sub.add_parser("run", help="一键：扫描 → 解题 → 作答 → 校验 → 报告")
    rn.add_argument("--total", type=int, default=None)
    rn.add_argument("--mode", choices=["bank_first", "bank_only", "ai_only"], default=None)
    rn.add_argument("--no-answer", action="store_true", help="只扫描和解题，不点击客户端")
    rn.add_argument("--paper-dir", default=None)
    rn.add_argument("--json", action="store_true")
    t = sub.add_parser("test-ai", help="测试 AI 接口连通性")
    t.add_argument("--settings", action="store_true")
    c = sub.add_parser("config", help="查看/修改设置")
    c.add_argument("--api-key", default=None)
    c.add_argument("--base-url", default=None)
    c.add_argument("--model", default=None)
    c.add_argument("--provider", default=None)
    c.add_argument("--timeout", type=float, default=None)
    c.add_argument("--json", action="store_true")
    co = sub.add_parser("codec-open", help="打开 TTLX 配置文件（编码文件自动解码；.edit.txt 直接载入）")
    co.add_argument("paths", nargs="+")
    ce = sub.add_parser("codec-encode", help="把 .edit.txt 还原写回原格式（自动备份 .bak 并回读校验）")
    ce.add_argument("paths", nargs="+")
    ce.add_argument("--json", action="store_true")
    sub.add_parser("edge-guard", help="命令行启动 Edge 练习保护（关闭 Edge 或 Ctrl+C 后自动恢复客户端）")
    qp = sub.add_parser("questions", help="列出/搜索/编辑/删除统一题库")
    qp.add_argument("--json", action="store_true", help="以 JSON 输出")
    qp.add_argument("--search", "-s", default="", help="按题干、选项、解析、来源搜索")
    qp.add_argument("--kind", choices=["all", "choice", "mysql", "explained"], default="all")
    qp.add_argument("--page", type=int, default=1)
    qp.add_argument("--page-size", type=int, default=20)
    qp.add_argument("--show", default=None, help="显示指定 id 的完整题目 JSON")
    qp.add_argument("--edit", nargs=2, metavar=("ID", "JSON"), default=None, help="修改题目，JSON 如 {\"answer\":\"B\",\"explanation\":\"...\"}")
    qp.add_argument("--delete", nargs="+", metavar="ID", default=None, help="删除一题或多题")
    qp.add_argument("--delete-query", default=None, help="删除匹配 --search/--kind 的全部题目")
    qp.add_argument("--yes", action="store_true", help="确认批量删除")
    qp.add_argument("--export", default=None, help="导出为 JSON 文件")
    qp.add_argument("--import", dest="import_path", default=None, help="从 JSON 文件导入题目")
    qp.add_argument("--replace", action="store_true", help="导入时替换全部题库")
    sub.add_parser("storage", help="存储状态、备份、恢复")
    sb = sub.add_parser("backup", help="立即备份 SQLite 数据库到 data/backups/")
    sb.add_argument("--label", default="manual")
    sb.add_argument("--json", action="store_true")
    sr = sub.add_parser("restore", help="从备份恢复数据库（会先自动保存当前库的安全快照）")
    sr.add_argument("backup")
    sl = sub.add_parser("backups", help="列出可用备份")
    sl.add_argument("--json", action="store_true")
    sub.add_parser("wlks-status", help="WLKS 客户端与练习 MySQL 状态")
    sub.add_parser("wlks-read", help="读取并收集 WLKS 当前 MySQL 实操题")
    sub.add_parser("wlks-guide", help="显示当前 MySQL 题的参考解答步骤")
    ws = sub.add_parser("wlks-sql", help="在练习 MySQL 上执行一条 SQL 并显示结果")
    ws.add_argument("sql")
    wa = sub.add_parser("wlks-apply", help="应用参考解答（写数据库与答题文件，需 --confirm）")
    wa.add_argument("--confirm", action="store_true")
    return p


def main(argv: list[str] | None = None) -> int:
    _setup_console()
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.cmd == "bridge":
        from .bridge import main as bridge_main
        return bridge_main()
    agent = Agent(emit=_printer)
    try:
        if args.cmd == "status":
            st = agent.status()
            c = st["client"]
            print(f"TTLX Studio Agent {st['version']} · Python {st['python']}")
            print(f"客户端: {'运行中' if c.get('running') else '未运行'} | 窗口: {c.get('title') or '无'} | 安装目录: {'存在' if c.get('installed') else '未找到'}")
            print(f"落盘目录: {c.get('answer_root')} | {'存在' if c.get('answer_root_exists') else '尚未生成'} | 练习卷目录 {len(c.get('paper_dirs') or [])} 个")
            bs = st["bank"].get("stats") or {}
            print(f"题库: {bs.get('papers', 0)} 份记录 / {bs.get('question_papers', 0)} 份可检索试卷 / {bs.get('questions', 0)} 题 / 含解析 {bs.get('explained', 0)} 题")
            ai = st["ai"]
            print(f"AI: {'已配置' if ai.get('ready') else '未配置'} | {ai.get('provider')} · {ai.get('model')} · {ai.get('base_url')} | Key {'已保存' if ai.get('api_key_set') else '未设置'}")
            sr = st["saved_reader"]
            print(f"落盘回读: {'可用' if sr.get('available') else '不可用'} ({sr.get('message')})")
            if c.get("latest_paper"):
                print(f"最近练习卷: {c['latest_paper']['name']} · {c['latest_paper']['files']} 个文件 · {c['latest_paper']['mtime_text']}")
            return 0
        if args.cmd == "bank":
            if args.rebuild:
                summary = agent.rebuild_bank()
                print("题库已重建:", json.dumps(summary["stats"], ensure_ascii=False))
            if args.full:
                _out(agent.get_bank(), as_json=True)
            elif args.json:
                _out(agent._require_bank().summary(), as_json=True)
            else:
                bank = agent._require_bank()
                print(f"题库构建于 {bank.data.get('built_at')} · 来源 {bank.data.get('source')}")
                for p in bank.papers:
                    qs = p.get("questions") or []
                    exp = sum(1 for q in qs if q.get("explanation"))
                    kind = "答案存档" if p.get("kind") == "answers_only" else "练习卷"
                    print(f"  {p['id']:<12} {kind}  {p.get('count', len(qs)):>3} 题  解析 {exp:>3}  {p.get('title')}")
                print(f"共 {bank.stats.get('questions')} 题（去重题干 {bank.stats.get('unique_stems')} 个），可回读解析 {bank.stats.get('explained')} 题")
            return 0
        if args.cmd == "runs":
            runs = agent.list_runs(50)
            if args.json:
                _out(runs, as_json=True)
            else:
                for r in runs:
                    print(f"{r.get('run_id')}  {r.get('status'):<16} {r.get('mode', ''):<11}  {r.get('message', '')[:60]}")
            return 0
        if args.cmd == "scan":
            res = agent.scan(args.total)
            _out(res)
            return 0
        if args.cmd == "solve":
            res = agent.solve(args.run, args.mode, use_cache=not args.no_cache)
            _out(res)
            return 0 if res.get("ready_to_answer") else 2
        if args.cmd == "answer":
            res = agent.answer(args.run, args.answers, allow_partial=args.allow_partial, paper_dir=args.paper_dir)
            _out({"answer": res["answer"], "verify": {k: v for k, v in res["verify"].items() if k not in {"statuses", "saved"}}})
            return 0 if res["verify"].get("ok") else 2
        if args.cmd == "verify":
            res = agent.verify(args.run)
            for s in res.get("statuses") or []:
                mark = "OK" if s["status"] in {"ok", "ok_already_selected"} else "!!"
                print(f"{mark} Q{s['q']:<3} 期望 {s['expected'] or '?'} 实际 {s['actual'] or '-'} [{s['status']}] {s['message']}")
            print(res["message"])
            return 0 if res.get("ok") else 2
        if args.cmd == "report":
            res = agent.report(args.run)
            if args.json:
                _out(res, as_json=True)
            else:
                print(f"报告已生成: {res['path']} ({res['bytes']} bytes)")
            return 0
        if args.cmd == "run":
            res = agent.run(args.total, args.mode, auto_answer=False if args.no_answer else None, paper_dir=args.paper_dir)
            if args.json:
                _out(res, as_json=True)
            else:
                print(f"运行 {res.get('run_id')} 结束: {res.get('status')} · {res.get('message', '')}")
                if res.get("report_path"):
                    print(f"报告: {res['report_path']}")
                if res.get("solve"):
                    print("解题统计:", json.dumps(res["solve"].get("stats"), ensure_ascii=False))
                    for u in res["solve"].get("unsolved") or []:
                        print(f"  未解出 Q{u['q']}: {u['reason']}")
            return 0 if res.get("ok") else 2
        if args.cmd == "test-ai":
            res = agent.test_ai()
            _out(res)
            return 0 if res.get("ok") else 2
        if args.cmd == "config":
            patch: dict[str, Any] = {"ai": {}}
            if args.api_key is not None:
                patch["ai"]["api_key"] = args.api_key
            if args.base_url is not None:
                patch["ai"]["base_url"] = args.base_url
            if args.model is not None:
                patch["ai"]["model"] = args.model
            if args.provider is not None:
                patch["ai"]["provider"] = args.provider
            if args.timeout is not None:
                patch["ai"]["timeout"] = args.timeout
            if patch["ai"]:
                agent.save_config(patch)
            _out(agent.get_config(), as_json=args.json)
            return 0
        if args.cmd == "codec-open":
            rc = 0
            for path in args.paths:
                try:
                    res = agent.codec_open(path)
                    print(f"[{res['kind']}] {res['source']}")
                    print(f"  项数 {res['count']} · 容量 {res.get('capacity')} · 版本 {res.get('version')} · 目标 {res['target']}")
                    print(f"  编辑文本: {res['edit_path']}" + (f" · 旧编辑文件备份: {res['backup_edit']}" if res.get("backup_edit") else ""))
                except Exception as exc:
                    print(f"错误: {exc}", file=sys.stderr)
                    rc = 2
            return rc
        if args.cmd == "codec-encode":
            from .codec import codec_encode_file
            rc = 0
            for path in args.paths:
                try:
                    res = codec_encode_file(path)
                    if args.json:
                        _out(res, as_json=True)
                    else:
                        print(f"[还原] {res['target']}")
                        print(f"  {res['message']} · {res['count']} 项 · 容量 {res.get('capacity')} · 版本 {res.get('version')}")
                        if res.get("backup"):
                            print(f"  原文件备份: {res['backup']}")
                except Exception as exc:
                    print(f"错误: {exc}", file=sys.stderr)
                    rc = 2
            return rc
        if args.cmd == "edge-guard":
            agent = Agent(emit=lambda _e, _p: None)
            try:
                st = agent.edge_guard_start()
            except Exception as exc:
                print(f"错误: {exc}", file=sys.stderr)
                return 2
            seen = 0
            print(f"Edge 练习保护已启动（{st.get('process_name')}），关闭 Edge 后自动恢复；按 Ctrl+C 可提前结束。")
            try:
                while True:
                    time.sleep(0.4)
                    cur = agent.edge_guard.status()
                    logs = cur.get("logs") or []
                    for entry in logs[seen:]:
                        print(f"[{entry.get('time')}] {entry.get('text')}")
                    seen = len(logs)
                    if not cur.get("active"):
                        break
            except KeyboardInterrupt:
                print("正在结束保护并恢复客户端…")
            finally:
                final = agent.edge_guard_stop()
                for entry in (final.get("logs") or [])[seen:]:
                    print(f"[{entry.get('time')}] {entry.get('text')}")
            return 0
        if args.cmd == "questions":
            if args.show:
                rec = agent.questions.get(args.show)
                if rec is None:
                    print(f"找不到题目: {args.show}", file=sys.stderr)
                    return 2
                print(json.dumps(rec, ensure_ascii=False, indent=1))
                return 0
            if args.edit:
                qid, raw = args.edit
                try:
                    patch = json.loads(raw)
                except Exception as exc:
                    print(f"修改内容不是合法 JSON: {exc}", file=sys.stderr)
                    return 2
                out = agent.update_question(qid, patch)
                print(f"已修改：{out['question'].get('title') or out['question'].get('stem')}")
                return 0
            if args.delete:
                out = agent.delete_questions(args.delete)
                print(f"已删除 {out['deleted']} 道题；当前共 {out['stats']['total']} 道")
                return 0
            if args.delete_query is not None:
                if not args.yes:
                    probe = agent.questions.search(args.delete_query, kind=args.kind, page=1, page_size=1)
                    print(f"将删除匹配的 {probe['total']} 道题；请加 --yes 确认。")
                    return 2
                out = agent.delete_questions(all_matching={"query": args.delete_query, "kind": args.kind})
                print(f"已删除 {out['deleted']} 道题；当前共 {out['stats']['total']} 道")
                return 0
            if args.export:
                out = agent.export_questions(kind=args.kind, output=args.export)
                print(f"已导出 {out['count']} 道题到 {out['path']}")
                return 0
            if args.import_path:
                out = agent.import_questions(args.import_path, replace=args.replace)
                print(f"已导入 {out['imported']} 道题；当前共 {out['total']} 道")
                return 0
            res = agent.get_questions(query=args.search, kind=args.kind, page=args.page, page_size=args.page_size)
            if args.json:
                _out(res, as_json=True)
                return 0
            st = res["stats"]
            print(f"共 {st['total']} 道题：单选 {st['choice']} · MySQL 实操 {st['mysql_practical']} · 含解析 {st['explained']} · AI 学习 {st['ai_learned']}")
            if args.search or args.kind != "all":
                print(f"当前筛选：{res['total']} 道（第 {res['page']}/{res['pages']} 页）")
            for q in res["items"]:
                if q.get("kind") == "mysql_practical":
                    print(f"  [{q.get('id')}] {q.get('title')} · {len(q.get('tasks') or [])} 项任务")
                else:
                    print(f"  [{q.get('id')}] {q.get('stem','')[:52]}  答案 {q.get('answer')}  来源 {len(q.get('sources') or [])}")
            return 0
        if args.cmd == "storage":
            info = agent.storage_info()
            info["questions"] = agent.questions.stats()
            _out(info, as_json=True)
            return 0
        if args.cmd == "backup":
            res = agent.backup_storage(args.label)
            if args.json:
                _out(res, as_json=True)
            else:
                print(f"已备份到 {res['path']}")
            return 0
        if args.cmd == "backups":
            items = agent.list_backups()
            if args.json:
                _out(items, as_json=True)
            else:
                for b in items:
                    print(f"{b['modified']}  {b['bytes']:>10,} 字节  {b['name']}")
                if not items:
                    print("暂无备份")
            return 0
        if args.cmd == "restore":
            res = agent.restore_storage(args.backup)
            print(f"已从 {res['restored_from']} 恢复，共 {res['questions']} 道题；恢复前安全快照：{res['safety_backup']}")
            return 0
        if args.cmd == "wlks-status":
            _out(agent.wlks_status(), as_json=True)
            return 0
        if args.cmd == "wlks-read":
            rec = agent.wlks_read_question()
            print(f"已读取并收集：{rec['title']} · {len(rec['tasks'])} 项任务 · 答题文件夹 {rec['answer_folder']} · 数据库 {rec['database']}")
            for t in rec["tasks"]:
                print(f"  {t['no']}. {t['text'].splitlines()[0][:80]}")
            return 0
        if args.cmd == "wlks-guide":
            g = agent.wlks_guide()
            if not g.get("available"):
                print(g.get("message") or "暂无内置参考解答")
                return 2
            print(g["title"])
            for s in g["steps"]:
                print(f"\n第 {s['no']} 步 · {s['title']}\n  {s['explain']}")
                if s.get("sql_display"):
                    print(s["sql_display"])
                if s.get("file"):
                    print(f"  答案文件 {s['file']}:\n{s.get('content') or ''}")
            return 0
        if args.cmd == "wlks-sql":
            res = agent.wlks_run_sql(args.sql)
            if res.get("kind") == "result":
                print("  |  ".join(res["columns"]))
                for row in res["rows"][:100]:
                    print("  |  ".join(str(v) for v in row))
                print(f"共 {res['rowcount']} 行")
            else:
                print(f"执行成功，影响 {res.get('rowcount')} 行")
            return 0
        if args.cmd == "wlks-apply":
            res = agent.wlks_apply_all(confirm=args.confirm)
            _out(res, as_json=True)
            return 0 if res.get("ok") else 2
    except (AgentError, AutomationError, AnswerError, AIError, CancelledError, FileNotFoundError) as exc:
        print(f"错误: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
