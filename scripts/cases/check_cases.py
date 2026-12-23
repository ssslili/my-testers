"""Validate and summarize the results of a case-driven run.

Usage:
  python scripts/cases/check_cases.py --cases results/<run>/cases.json --out results/<run>
        [--app-id PKG] [--verify 1]

Checks every imported case has a result, every verdict has screenshot evidence,
overrides PASS when a crash/ANR or a required `expect_text` was detected, and
writes findings.json + summary.md. With --verify, FAIL/BLOCKED verdicts get an
independent second-opinion review (briefs/verify_case.md).

Exit codes: 0 all cases PASS; 2 at least one FAIL/BLOCKED/ERROR/INVALID; 1 bad input.
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import REPO, SEVERITIES, now, read_json, run_claude, safe_name, update_run_info  # noqa: E402

VALID_VERDICTS = ("PASS", "FAIL", "BLOCKED")
BAD_VERDICTS = ("ERROR", "NOT_RUN", "INVALID")


def rel_to_repo(path):
    try:
        return Path(path).resolve().relative_to(REPO).as_posix()
    except ValueError:
        return str(Path(path).resolve()).replace("\\", "/")


def norm_screen(s):
    s = str(s or "").strip()
    s = re.sub(r"\.(png|xml)$", "", s, flags=re.I)
    m = re.search(r"(\d+)$", s)
    if not m:
        return ""
    n = int(m.group(1))
    return f"{n:02d}" if n < 100 else str(n)


def check_screens(case_dir, screens):
    raw = screens if isinstance(screens, list) else ([screens] if screens else [])
    valid, missing = [], []
    for s in raw:
        nn = norm_screen(s)
        if nn and (case_dir / f"{nn}.png").is_file():
            if nn not in valid:
                valid.append(nn)
        else:
            missing.append(str(s))
    return valid, missing


def xml_texts(case_dir, screens):
    found = set()
    for nn in screens:
        p = case_dir / f"{nn}.xml"
        if not p.is_file():
            continue
        try:
            import xml.etree.ElementTree as ET
            root = ET.parse(p).getroot()
        except Exception:
            continue
        for node in root.iter("node"):
            for key in ("text", "content-desc"):
                text = re.sub(r"\s+", " ", node.get(key) or "").strip()
                if text:
                    found.add(text)
    return found


def squeeze(s):
    return re.sub(r"\s+", " ", str(s or "")).strip()


def device_errors(case_dir, app_id):
    texts = []
    for name in ("device-errors.txt", "device-errors.log"):
        p = case_dir / name
        if p.is_file():
            try:
                texts.append(p.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                pass
    full = "\n".join(texts)
    lines = [l.strip() for l in full.splitlines() if l.strip() and not l.strip().startswith("===")]
    fatal = any("FATAL EXCEPTION" in l or "FATAL EXCEPTION" in l for l in lines)
    proc_lines = [l for l in lines if "Process:" in l]
    app_proc = [l for l in proc_lines if app_id and app_id in l]
    other_proc = [l for l in proc_lines if app_id and app_id not in l]
    am_crash = any("am_crash" in l and (not app_id or app_id in l) for l in lines)
    crash = bool(app_proc or am_crash or (fatal and not other_proc))
    anr = any(("ANR in " + app_id) in l or ("am_anr" in l and (not app_id or app_id in l)) for l in lines) \
        if app_id else any("ANR in " in l or "am_anr" in l for l in lines)
    return crash, anr, lines


def normalize_issues(raw_issues, valid_screens, case_id):
    issues = []
    if not isinstance(raw_issues, list):
        return issues
    for it in raw_issues:
        if not isinstance(it, dict) or not str(it.get("title", "")).strip():
            continue
        sev = str(it.get("severity", "major")).strip().lower()
        if sev not in SEVERITIES:
            sev = "major"
        screens = it.get("screens")
        if isinstance(screens, str):
            screens = [screens]
        if not isinstance(screens, list):
            screens = []
        screens = [norm_screen(s) for s in screens]
        screens = [s for s in dict.fromkeys(screens) if s and s in valid_screens]
        if not screens:
            screens = valid_screens[:1]
        issues.append({
            "case_id": case_id,
            "title": squeeze(it.get("title"))[:160],
            "severity": sev,
            "screen": squeeze(it.get("screen"))[:80],
            "screens": screens,
        })
    return issues


def evaluate_case(case, case_dir, app_id):
    """Return the evaluated record for one case from files on disk."""
    cid = case.get("id", "?")
    rec = {
        "id": cid,
        "title": case.get("title", ""),
        "module": case.get("module", ""),
        "precondition": case.get("precondition", ""),
        "steps": case.get("steps", []),
        "expected": case.get("expected", ""),
        "priority": case.get("priority", ""),
        "verdict": "NOT_RUN",
        "agent_verdict": "",
        "screens": [],
        "missing_screens": [],
        "actual": "",
        "blocked_at": "",
        "note": "",
        "score": None,
        "steps_done": [],
        "problems": [],
        "crash": False,
        "anr": False,
        "crash_evidence": [],
        "issues": [],
        "agent_status": "",
        "turns": None,
        "cost": None,
        "review": None,
    }
    meta = read_json(case_dir / "agent-meta.json", default={}) or {}
    rec["agent_status"] = meta.get("agent_status", "")
    rec["turns"] = meta.get("num_turns")
    rec["cost"] = meta.get("total_cost_usd")

    crash, anr, dev_lines = device_errors(case_dir, app_id)
    rec["crash"], rec["anr"] = crash, anr
    if crash or anr:
        rec["crash_evidence"] = dev_lines[:80]

    raw = read_json(case_dir / "verdict.json")
    if not isinstance(raw, dict):
        rec["problems"].append("没有生成有效的 verdict.json")
        rec["verdict"] = "ERROR" if (meta.get("agent_status") or "") not in ("", "finished") else "NOT_RUN"
        if crash or anr:
            rec["verdict"] = "FAIL"
            rec["problems"].append("虽无判定，但自动捕获到崩溃/ANR")
        rec["issues"] = normalize_issues([], [], cid)
        if crash or anr:
            rec["issues"] = [{
                "case_id": cid,
                "title": "应用崩溃 (自动捕获)" if crash else "应用无响应 ANR (自动捕获)",
                "severity": "blocker" if crash else "major",
                "screen": "",
                "screens": [],
                "auto": True,
            }]
        return rec

    agent_v = str(raw.get("verdict", "")).strip().upper()
    rec["agent_verdict"] = agent_v
    rec["actual"] = squeeze(raw.get("actual"))
    sc = raw.get("score")
    if isinstance(sc, bool) or sc is None or sc == "":
        sc = None
    else:
        try:
            sc = float(sc)
        except (TypeError, ValueError):
            rec["problems"].append(f"score 不是数字: {raw.get('score')!r}")
            sc = None
        if sc is not None and not (0 <= sc <= 10):
            rec["problems"].append(f"score 超出 0-10: {raw.get('score')!r}")
            sc = None
    rec["score"] = sc
    rec["blocked_at"] = squeeze(raw.get("blocked_at"))
    rec["note"] = squeeze(raw.get("note"))
    rec["expected"] = squeeze(raw.get("expected") or case.get("expected", "")) or squeeze(case.get("expected", ""))
    sd = raw.get("steps_done")
    rec["steps_done"] = [squeeze(x) for x in sd] if isinstance(sd, list) else []

    valid, missing = check_screens(case_dir, raw.get("screens"))
    rec["screens"], rec["missing_screens"] = valid, missing

    rec["verdict"] = agent_v if agent_v in VALID_VERDICTS else "INVALID"
    if agent_v not in VALID_VERDICTS:
        rec["problems"].append(f"verdict 值不合法: {raw.get('verdict')!r}")
    rid = raw.get("id")
    if rid and str(rid).strip() != cid:
        rec["problems"].append(f"verdict.json 的 id ({rid}) 与用例编号 ({cid}) 不一致")
        rec["verdict"] = "INVALID"
    if missing:
        rec["problems"].append("引用了不存在的截图: " + ", ".join(missing))
        rec["verdict"] = "INVALID"
    if not valid and rec["verdict"] in ("PASS", "FAIL"):
        rec["problems"].append("没有任何有效截图证据")
        rec["verdict"] = "INVALID"
    if rec["verdict"] == "FAIL" and not rec["actual"] and not rec["note"]:
        rec["problems"].append("FAIL 未填写实际结果/备注")
    if rec["verdict"] == "BLOCKED" and not rec["blocked_at"] and not rec["note"]:
        rec["problems"].append("BLOCKED 未说明卡在哪一步")
        rec["verdict"] = "INVALID"

    # deterministic expected-text check (only when the case lists required texts)
    expect_text = case.get("expect_text") or []
    if rec["verdict"] == "PASS" and expect_text and valid:
        seen = xml_texts(case_dir, valid)
        seen_joined = "\n".join(seen)
        missing_text = [t for t in expect_text if squeeze(t) not in seen and squeeze(t) not in seen_joined]
        if missing_text:
            rec["problems"].append("预期包含文字未出现在截图的界面树中: " + ", ".join(missing_text))
            rec["verdict"] = "FAIL"
            rec["note"] = (rec["note"] + " | " if rec["note"] else "") + \
                "自动文本校验改判 FAIL: 缺少 " + ", ".join(missing_text)

    # deterministic crash / ANR override
    if (crash or anr) and rec["verdict"] != "FAIL":
        rec["problems"].append("自动捕获到" + ("应用崩溃" if crash else "ANR") +
                               f"，原判定 {rec['verdict'] or '无'} 改判 FAIL")
        rec["verdict"] = "FAIL"

    issues = normalize_issues(raw.get("issues"), valid, cid)
    if crash or anr:
        issues.append({
            "case_id": cid,
            "title": "应用崩溃 (自动捕获)" if crash else "应用无响应 ANR (自动捕获)",
            "severity": "blocker" if crash else "major",
            "screen": rec["title"],
            "screens": valid[-1:],
            "auto": True,
        })
    if any("预期包含文字" in p for p in rec["problems"]) and not issues:
        issues.append({
            "case_id": cid,
            "title": "预期结果未出现 (自动文本校验)",
            "severity": "major",
            "screen": rec["title"],
            "screens": valid[-1:],
            "auto": True,
        })
    rec["issues"] = issues
    return rec


def verify_case(case, case_dir, app_id):
    """Second-opinion check of a FAIL/BLOCKED/INVALID verdict. Returns review dict or None."""
    case_rel = rel_to_repo(case_dir)
    prompt = (
        f"Read briefs/verify_case.md and verify the test-case verdict in {case_rel}. "
        f"CASE_DIR={case_rel} CASE_ID={case.get('id')} PLATFORM=android APP_ID={app_id}. "
        "Only write CASE_DIR/review.json with the Write tool, then stop."
    )
    rc = run_claude(prompt, case_dir / "review-output.json", case_dir / "review-errors.txt",
                    max_turns=12, use_shim=False)
    review = read_json(case_dir / "review.json")
    if isinstance(review, dict):
        review["agree"] = bool(review.get("agree"))
        review["reason"] = squeeze(review.get("reason"))[:400]
        return review
    return {"agree": None, "reason": f"复核未完成 (exit {rc})"}


def counts_of(records):
    counts = {v: 0 for v in ("PASS", "FAIL", "BLOCKED", "ERROR", "NOT_RUN", "INVALID")}
    for r in records:
        counts[r["verdict"]] = counts.get(r["verdict"], 0) + 1
    return counts


def write_outputs(cases_data, records, out_dir, app_id):
    out_dir = Path(out_dir)
    run_info = read_json(out_dir / "run_info.json", default={}) or {}
    counts = counts_of(records)
    issues = [i for r in records for i in r["issues"]]
    turns = [r["turns"] for r in records if isinstance(r.get("turns"), (int, float))]
    costs = [r["cost"] for r in records if isinstance(r.get("cost"), (int, float))]

    findings = {
        "run": {
            "mode": "cases",
            "app": run_info.get("app", {}),
            "device": run_info.get("device", {}),
            "started_at": run_info.get("started_at", ""),
            "finished_at": now(),
            "source": cases_data.get("source", ""),
        },
        "counts": counts,
        "cases": [{k: r[k] for k in ("id", "title", "module", "verdict", "agent_verdict", "score",
                                     "screens", "missing_screens", "note", "actual", "blocked_at",
                                     "problems", "crash", "anr", "turns", "cost", "review")} for r in records],
        "issues": issues,
    }
    scored = [r["score"] for r in records if isinstance(r.get("score"), (int, float))]
    overall_score = round(sum(scored) / len(scored), 1) if scored else None
    findings["score"] = overall_score
    (out_dir / "findings.json").write_text(json.dumps(findings, ensure_ascii=False, indent=2), encoding="utf-8")

    app = run_info.get("app", {})
    dev = run_info.get("device", {})
    lines = ["# 测试用例执行总结", ""]
    lines.append(f"- 应用: {app.get('app_name', '?')} ({app.get('package', app_id or '?')}) "
                 f"版本 {app.get('version_name', '?')}({app.get('version_code', '?')})")
    if app.get("sha256"):
        lines.append(f"- APK SHA256: `{app.get('sha256')}`")
    lines.append(f"- 设备: {dev.get('model', '?')} (Android {dev.get('android_release', '?')}, "
                 f"serial {dev.get('serial', '?')})")
    lines.append(f"- 执行完成时间: {now()}")
    lines.append(f"- 用例总数 {len(records)}: 通过 {counts.get('PASS', 0)} / 失败 {counts.get('FAIL', 0)} / "
                 f"阻塞 {counts.get('BLOCKED', 0)} / 错误 {counts.get('ERROR', 0)} / "
                 f"未执行 {counts.get('NOT_RUN', 0)} / 无效 {counts.get('INVALID', 0)}")
    scored = [r["score"] for r in records if isinstance(r.get("score"), (int, float))]
    if scored:
        lines.append(f"- 综合评分: {sum(scored) / len(scored):.1f}/10（基于 {len(scored)} 条用例评分）")
    else:
        lines.append("- 综合评分: 无（本批结果未提供 score）")
    if turns or costs:
        lines.append(f"- 模型轮数合计: {int(sum(turns)) if turns else '?'}  估算费用合计: ${sum(costs):.2f}")
    lines += ["", "## 结果一览", "", "| 用例 | 标题 | 模块 | 判定 | 评分 | 截图 | 说明 |",
              "|---|---|---|---|---|---|---|"]
    for r in records:
        verdict_txt = r["verdict"]
        if r.get("review") and r["review"].get("agree") is False:
            verdict_txt += " (复核存疑)"
        note = r["note"] or r["blocked_at"] or ("; ".join(r["problems"]) if r["problems"] else "")
        note = note.replace("|", "/").replace("\n", " ")[:120]
        score_txt = f"{r['score']:g}" if isinstance(r.get("score"), (int, float)) else "-"
        lines.append(f"| {r['id']} | {r['title'].replace('|', '/')} | {r['module']} | {verdict_txt} | "
                     f"{score_txt} | {', '.join(r['screens']) or '-'} | {note} |")

    details = [r for r in records if r["verdict"] != "PASS"]
    if details:
        lines += ["", "## 失败 / 阻塞 / 异常详情", ""]
        for r in details:
            lines.append(f"### {r['id']} {r['title']} — {r['verdict']}"
                         + (f"（测试员原判定: {r['agent_verdict']}）" if r["agent_verdict"] and r["agent_verdict"] != r["verdict"] else ""))
            if r["steps"]:
                lines.append("- 步骤: " + " -> ".join(r["steps"]))
            lines.append(f"- 预期: {r['expected']}")
            if r["actual"]:
                lines.append(f"- 实际: {r['actual']}")
            if r["blocked_at"]:
                lines.append(f"- 卡在: {r['blocked_at']}")
            if r["note"]:
                lines.append(f"- 备注: {r['note']}")
            lines.append(f"- 截图: {', '.join(r['screens']) or '无'}")
            if r["problems"]:
                lines.append("- 校验问题: " + "; ".join(r["problems"]))
            if r.get("review"):
                rv = r["review"]
                txt = {True: "一致", False: "存疑", None: "未完成"}.get(rv.get("agree"), "?")
                lines.append(f"- 二级复核: {txt} — {rv.get('reason', '')}")
            if r["crash_evidence"]:
                lines += ["- 设备日志(截取):", "```", *r["crash_evidence"][:15], "```"]
            lines.append("")

    if issues:
        lines += ["## 问题列表", "", "| 严重度 | 问题 | 用例 | 截图 |", "|---|---|---|---|"]
        order = {s: i for i, s in enumerate(SEVERITIES)}
        for it in sorted(issues, key=lambda x: order.get(x.get("severity", "major"), 9)):
            lines.append(f"| {it['severity']} | {it['title'].replace('|', '/')} | {it.get('case_id', '')} | "
                         f"{', '.join(it.get('screens', [])) or '-'} |")
        lines.append("")
    suspicious = [r["id"] for r in records if r.get("review") and r["review"].get("agree") is False]
    if suspicious:
        lines += ["## 需要人工复核的用例", "", "- " + ", ".join(suspicious), ""]
    if counts.get("FAIL", 0) == 0 and counts.get("BLOCKED", 0) == 0 and \
            counts.get("INVALID", 0) == 0 and counts.get("ERROR", 0) == 0 and counts.get("NOT_RUN", 0) == 0:
        lines += ["全部用例通过。", ""]
    else:
        lines += ["存在未通过的用例，请按上表核对截图与日志后再转问题单。", ""]
    (out_dir / "summary.md").write_text("\n".join(lines), encoding="utf-8")
    return counts, findings


def main(argv=None):
    ap = argparse.ArgumentParser(description="Validate and summarize a case-driven run")
    ap.add_argument("--cases", required=True, help="cases.json produced by import_cases.py")
    ap.add_argument("--out", required=True, help="run directory")
    ap.add_argument("--app-id", default="")
    ap.add_argument("--verify", default="", help="1/true: review FAIL/BLOCKED with a second model pass")
    args = ap.parse_args(argv)
    out_dir = Path(args.out)
    cases_path = Path(args.cases)
    if not cases_path.is_file():
        print(f"[校验] 找不到 cases.json: {cases_path}", file=sys.stderr)
        return 1
    cases_data = read_json(cases_path, default={}) or {}
    cases = cases_data.get("cases", [])
    app_id = args.app_id
    if not app_id:
        app_id = (read_json(out_dir / "run_info.json", default={}) or {}).get("app", {}).get("package", "")
    records = []
    for case in cases:
        case_dir = out_dir / "cases" / safe_name(str(case.get("id", "")))
        rec = evaluate_case(case, case_dir, app_id)
        records.append(rec)
        print(f"[结果] {rec['id']} {rec['verdict']} 截图={','.join(rec['screens']) or '-'}"
              + (f" 问题: {'; '.join(rec['problems'])}" if rec["problems"] else ""))
    if args.verify.lower() in ("1", "true", "yes", "on"):
        for rec, case in zip(records, cases):
            if rec["verdict"] == "FAIL":
                case_dir = out_dir / "cases" / safe_name(str(case.get("id", "")))
                rec["review"] = verify_case(case, case_dir, app_id)
                print(f"[复核] {rec['id']} {rec['review'].get('agree')}: {rec['review'].get('reason')}")
    counts, findings = write_outputs(cases_data, records, out_dir, app_id)
    update_run_info(out_dir, {"finished_at": now(), "result_counts": counts})
    print(f"[汇总] 总 {len(records)} 条: 通过 {counts.get('PASS', 0)} 失败 {counts.get('FAIL', 0)} "
          f"阻塞 {counts.get('BLOCKED', 0)} 其他 {counts.get('ERROR', 0) + counts.get('NOT_RUN', 0) + counts.get('INVALID', 0)}"
          + (f" 综合评分 {findings.get('score')}/10" if findings.get("score") is not None else ""))
    print(f"[汇总] 见 {out_dir / 'summary.md'}")
    ok = counts.get("PASS", 0) == len(records)
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
