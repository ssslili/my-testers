"""Check and summarize a new-user (blind exploration) run.

Usage:
  python scripts/cases/check_newuser.py --out results/<run> [--app-id PKG] [--min-screens 5]

Reads the screenshots' UI trees (NN.xml), actions.tsv, device errors and the
agent's findings.json/report.md, validates that every issue cites real
screenshots and that the required coverage checklist is answered, then writes
summary.md + check.json.

Coverage level:
  充分: report + findings valid, all 6 coverage categories answered, at least
        min-screens distinct screens, every issue cites an existing screenshot
  偏窄: fewer distinct screens than min-screens, or checklist/evidence problems
  不足: no report/findings, or fewer than 3 distinct screens

Exit codes: 0 充分 and no issues; 2 issues found / coverage incomplete / invalid.
"""
import argparse
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import SEVERITIES, now, read_json, update_run_info  # noqa: E402

CATEGORIES = ["first_launch", "navigation", "core_actions", "error_states",
              "background_relaunch", "accessibility"]
CATEGORY_CN = {
    "first_launch": "首次启动/权限/引导",
    "navigation": "入口与导航遍历",
    "core_actions": "核心操作",
    "error_states": "错误/空状态",
    "background_relaunch": "切后台/重启",
    "accessibility": "无障碍/布局",
}


def squeeze(s):
    return re.sub(r"\s+", " ", str(s or "")).strip()


def norm_screen(s, out_dir):
    s = str(s or "").strip()
    s = re.sub(r"\.(png|xml)$", "", s, flags=re.I)
    m = re.search(r"(\d+)$", s)
    if not m:
        return ""
    n = int(m.group(1))
    nn = f"{n:02d}" if n < 100 else str(n)
    return nn if (out_dir / f"{nn}.png").is_file() else ""


def screen_signatures(out_dir):
    sigs = {}
    for p in sorted(out_dir.glob("*.xml")):
        try:
            root = ET.parse(p).getroot()
        except Exception:
            continue
        texts = set()
        for node in root.iter("node"):
            for key in ("text", "content-desc"):
                t = squeeze(node.get(key))
                if not t:
                    continue
                if re.fullmatch(r"\d{1,2}:\d{2}", t):  # clock changes every minute
                    continue
                texts.add(t)
        if not texts:
            continue
        sig = hashlib.md5("\n".join(sorted(texts)).encode("utf-8")).hexdigest()[:12]
        sigs.setdefault(sig, []).append(p.stem)
    return sigs


def count_actions(out_dir):
    p = out_dir / "actions.tsv"
    taps = inputs = 0
    if not p.is_file():
        return taps, inputs
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.split("\t")
        if len(parts) >= 3 and parts[1] == "adb":
            rest = " ".join(parts[2:])
            if " tap " in rest or " swipe " in rest:
                taps += 1
            if " keyevent " in rest or " text " in rest:
                inputs += 1
    return taps, inputs


def device_errors(out_dir, app_id):
    texts = []
    for name in ("device-errors.txt", "device-errors.log"):
        p = out_dir / name
        if p.is_file():
            try:
                texts.append(p.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                pass
    lines = [l.strip() for l in "\n".join(texts).splitlines()
             if l.strip() and not l.strip().startswith("===")]
    fatal = any("FATAL EXCEPTION" in l for l in lines)
    proc_lines = [l for l in lines if "Process:" in l]
    app_proc = [l for l in proc_lines if app_id and app_id in l]
    other_proc = [l for l in proc_lines if app_id and app_id not in l]
    am_crash = any("am_crash" in l and (not app_id or app_id in l) for l in lines)
    crash = bool(app_proc or am_crash or (fatal and not other_proc))
    anr = any(("ANR in " + app_id) in l or ("am_anr" in l and (not app_id or app_id in l)) for l in lines) \
        if app_id else any("ANR in " in l or "am_anr" in l for l in lines)
    return crash, anr, lines


def check_coverage(findings):
    problems, skipped = [], []
    cov = findings.get("coverage") if isinstance(findings, dict) else None
    if not isinstance(cov, dict):
        return ["findings.json 缺少 coverage 覆盖记录"], 0, []
    cats = cov.get("categories")
    if not isinstance(cats, dict):
        problems.append("coverage.categories 缺失")
        cats = {}
    done_count = 0
    cat_rows = []
    for key in CATEGORIES:
        val = cats.get(key)
        if not isinstance(val, str) or not val.strip():
            problems.append(f"覆盖项缺失: {key}")
            cat_rows.append((key, "缺失", ""))
            continue
        v = val.strip()
        low = v.lower()
        if low.startswith("done"):
            done_count += 1
            cat_rows.append((key, "已完成", ""))
        elif low.startswith("skipped"):
            reason = re.sub(r"^skipped\s*[:：]?\s*", "", v, flags=re.I).strip()
            if reason:
                skipped.append(f"{key}: {reason}")
                cat_rows.append((key, "跳过", reason))
            else:
                problems.append(f"覆盖项 {key} 写了 skipped 但没有原因")
                cat_rows.append((key, "无效", v))
        else:
            problems.append(f"覆盖项 {key} 取值无效（应为 done 或 skipped: 原因）: {v[:40]}")
            cat_rows.append((key, "无效", v))
    areas = cov.get("areas")
    if not isinstance(areas, list) or not areas:
        problems.append("coverage.areas 缺失或为空（需列出访问过的界面/模块）")
        areas = []
    else:
        for i, a in enumerate(areas):
            if not isinstance(a, dict) or not squeeze(a.get("name")):
                problems.append(f"coverage.areas 第 {i + 1} 项缺少 name")
    return problems, done_count, (cat_rows, areas, skipped)


def check_issues(findings, out_dir):
    problems, issues = [], []
    raw = findings.get("issues") if isinstance(findings, dict) else None
    if not isinstance(raw, list):
        return ["findings.json 缺少 issues 列表"], []
    for i, it in enumerate(raw):
        if not isinstance(it, dict) or not squeeze(it.get("title")):
            problems.append(f"issues 第 {i + 1} 项缺少 title")
            continue
        sev = str(it.get("severity", "")).strip().lower()
        if sev not in SEVERITIES:
            problems.append(f"issues 第 {i + 1} 项 severity 无效: {it.get('severity')!r}")
            sev = "major"
        sc = it.get("screens")
        if isinstance(sc, str):
            sc = [sc]
        if not isinstance(sc, list) or not sc:
            problems.append(f"issue「{it.get('title')}」没有引用截图")
            sc_norm = []
        else:
            sc_norm = [norm_screen(s, out_dir) for s in sc]
            sc_norm = [s for s in dict.fromkeys(sc_norm) if s]
            if not sc_norm:
                problems.append(f"issue「{it.get('title')}」引用的截图不存在: {sc}")
        issues.append({
            "title": squeeze(it.get("title"))[:160],
            "severity": sev,
            "screen": squeeze(it.get("screen"))[:80],
            "screens": sc_norm,
        })
    return problems, issues


def main(argv=None):
    ap = argparse.ArgumentParser(description="Check a new-user exploration run")
    ap.add_argument("--out", required=True)
    ap.add_argument("--app-id", default="")
    ap.add_argument("--min-screens", type=int, default=5)
    args = ap.parse_args(argv)
    out_dir = Path(args.out)
    run_info = read_json(out_dir / "run_info.json", default={}) or {}
    app = run_info.get("app", {})
    app_id = args.app_id or app.get("package", "")

    report = out_dir / "report.md"
    findings = read_json(out_dir / "findings.json")
    problems = []
    if not report.is_file() or report.stat().st_size == 0:
        problems.append("没有生成 report.md")
    if not isinstance(findings, dict):
        problems.append("没有生成合法的 findings.json")
        findings = {}
    cov_problems, done_count, cov_extra = check_coverage(findings)
    prob_issues, issues = check_issues(findings, out_dir)
    problems += cov_problems + prob_issues
    cat_rows, areas, skipped = cov_extra if cov_extra else ([], [], [])

    sigs = screen_signatures(out_dir)
    distinct = len(sigs)
    pngs = sorted(p.name for p in out_dir.glob("*.png"))
    taps, inputs = count_actions(out_dir)
    crash, anr, dev_lines = device_errors(out_dir, app_id)
    score = findings.get("score")

    if not report.is_file() or not isinstance(read_json(out_dir / "findings.json"), dict) or distinct < 3:
        level = "不足"
    elif distinct < args.min_screens or cov_problems or prob_issues or not cov_extra:
        level = "偏窄"
    else:
        level = "充分"

    check = {
        "finished_at": now(),
        "app": app,
        "device": run_info.get("device", {}),
        "coverage_level": level,
        "distinct_screens": distinct,
        "screen_samples": {sig: shots[:3] for sig, shots in list(sigs.items())[:20]},
        "screenshots": len(pngs),
        "actions": {"tap_swipe": taps, "key_text": inputs},
        "crash": crash,
        "anr": anr,
        "score": score,
        "issues": issues,
        "coverage": {"categories_done": done_count, "categories": len(CATEGORIES),
                     "categories_detail": cat_rows, "skipped": skipped, "areas": areas},
        "problems": problems,
    }
    (out_dir / "check.json").write_text(json.dumps(check, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = ["# 新用户探索测试总结", ""]
    lines.append(f"- 应用: {app.get('app_name', '?')} ({app_id or '?'}) "
                 f"版本 {app.get('version_name', '?')}({app.get('version_code', '?')})")
    if app.get("sha256"):
        lines.append(f"- APK SHA256: `{app.get('sha256')}`")
    dev = run_info.get("device", {})
    lines.append(f"- 设备: {dev.get('model', '?')} (Android {dev.get('android_release', '?')}, "
                 f"serial {dev.get('serial', '?')})")
    lines.append(f"- 覆盖等级: **{level}**（不同界面 {distinct} 个，要求至少 {args.min_screens} 个；"
                 f"截图 {len(pngs)} 张；点击/滑动 {taps} 次）")
    lines.append(f"- 清单完成: {done_count}/{len(CATEGORIES)}，跳过 {len(skipped)} 项；"
                 f"问题 {len(issues)} 个；评分 {score if score is not None else '?'}/10")
    if crash:
        lines.append("- **自动捕获到应用崩溃**")
    if anr:
        lines.append("- **自动捕获到应用 ANR**")
    lines += ["", "## 覆盖清单", "", "| 项目 | 状态 | 说明 |", "|---|---|---|"]
    for key, status, detail in cat_rows:
        lines.append(f"| {CATEGORY_CN.get(key, key)} ({key}) | {status} | {str(detail).replace('|', '/')} |")
    if areas:
        lines += ["", "## 访问过的界面/模块", ""]
        for a in areas:
            mark = "已访问" if a.get("visited") else "未访问"
            lines.append(f"- [{mark}] {a.get('name', '?')} — {squeeze(a.get('note'))}")
    if issues:
        lines += ["", "## 问题列表", "", "| 严重度 | 问题 | 界面 | 截图 |", "|---|---|---|---|"]
        order = {s: i for i, s in enumerate(SEVERITIES)}
        for it in sorted(issues, key=lambda x: order.get(x.get("severity", "major"), 9)):
            lines.append(f"| {it['severity']} | {it['title'].replace('|', '/')} | {it['screen']} | "
                         f"{', '.join(it['screens']) or '-'} |")
    if problems:
        lines += ["", "## 校验发现的问题（需人工关注）", ""]
        lines += [f"- {p}" for p in problems]
    if level != "充分":
        lines += ["", "## 建议", "",
                  "- 覆盖不完整时，请先看上面列出的缺失项；可增大轮数（如 200）后重跑 `run_test.cmd new`。"]
    if dev_lines:
        lines += ["", "## 设备错误日志(截取)", "", "```", *dev_lines[:20], "```"]
    lines += ["", f"- 报告: {out_dir / 'report.md'}"]
    (out_dir / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    update_run_info(out_dir, {"finished_at": now(), "coverage_level": level,
                              "distinct_screens": distinct, "issues": len(issues)})
    print(f"[覆盖检查] 等级={level} 不同界面={distinct} 问题={len(issues)} "
          f"清单={done_count}/{len(CATEGORIES)} 截图={len(pngs)}")
    if problems:
        print("[覆盖检查] 需关注: " + "; ".join(problems))
    ok = level == "充分" and not issues and not problems and not crash and not anr
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
