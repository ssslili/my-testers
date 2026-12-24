"""GPT test plans. Device operations and judgments belong to the active Agent."""
import argparse
from collections import Counter
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re

from common import safe_name
from import_cases import load_cases

LEVELS = {"L0": "接入验证", "L1": "冒烟测试", "L2": "功能测试",
          "L3": "完整回归", "L4": "探索测试"}
GROUPS = ("功能", "异常", "边界", "兼容性")
RECORDER = "com.android.soundrecorder"
BUILTINS = {
    RECORDER: ("recorder_levels.md", [1, 2, 3, 2, 2]),
    "com.android.deskclock": ("osclock_levels.md", [1, 2, 1, 1, 4, 2, 3, 3, 1]),
}


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def write(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf8")
    tmp.replace(path)


def make_case(cid, module, title, steps, expected):
    return dict(id=cid, module=module, title=title, steps=steps, expected=expected,
                priority="", precondition="", expect_text=[], peer_policy="")


def select(cases, level):
    """Explicit module labels keep scope independent from defect severity."""
    selected = []
    tags = set()
    names = set()
    for c in cases:
        cid = c["id"]
        key = safe_name(cid).casefold()
        if key in names:
            raise ValueError(f"重复或目录名冲突: {cid}")
        names.add(key)
        parts = c["module"].split("/", 2)
        if (len(parts) != 3 or parts[0] not in ("L1","L2","L3")
                or parts[1] not in GROUPS or not parts[2].strip()):
            raise ValueError(f"{cid} 的模块需写为 L1/功能/模块名 等；原始未分级用例可用 init")
        if parts[0] <= level:
            tags.update(parts[:2])
            selected.append(c)
    needed = {"L1", "功能"}
    if level in ("L2", "L3"):
        needed.add("L2")
    if level == "L3":
        needed.update(["L3", *GROUPS])
    if needed - tags:
        raise ValueError("用例覆盖缺项: " + ", ".join(sorted(needed - tags)))
    return selected


def plan(args):
    parser = argparse.ArgumentParser(prog="run_gpt.cmd plan|start RUN")
    parser.add_argument("level", choices=LEVELS, type=str.upper)
    parser.add_argument("package")
    parser.add_argument("--cases", type=Path)
    parser.add_argument("--serial")
    parser.add_argument("--budget", type=int)
    parser.add_argument("--goal")
    opts = parser.parse_args(args)
    level = opts.level
    if not re.fullmatch(r"[A-Za-z][\w]*(?:\.[A-Za-z][\w]*)+", opts.package):
        raise ValueError("请提供目标应用包名")
    if level != "L4" and (opts.budget is not None or opts.goal is not None):
        raise ValueError("--budget 和 --goal 仅用于 L4")
    if level in ("L0","L4") and opts.cases:
        raise ValueError("L0/L4 不使用预设用例文件")
    meta = dict(level=level, package=opts.package, title=LEVELS[level])
    batch = dict(source="builtin", global_precondition="", imported_at=datetime.now().isoformat())
    if level == "L0":
        items = [make_case("TC-01","接入","启动与取证",
                           ["启动目标应用", "核对前台包名与首屏并截图"],
                           "目标应用首屏可见且截图可读取")]
    elif level == "L4":
        budget = 10 if opts.budget is None else opts.budget
        if not 1 <= budget <= 150:
            raise ValueError("探索场景预算范围 1～150")
        meta.update(budget=budget, goal=(opts.goal or "探索关键入口、异常与返回路径").strip())
        if not meta["goal"]:
            raise ValueError("探索目标不能为空")
        items = []
        batch["source"] = "exploration"
    else:
        source = opts.cases
        if opts.package in BUILTINS:
            filename, minima = BUILTINS[opts.package]
            default = Path("testcases") / filename
            source = source or default
            if source.resolve() == default.resolve():
                meta["min_screens"] = {f"TC-{i:02}": n for i,n in enumerate(minima,1)}
        if source is None:
            raise ValueError("请用 --cases 指定该应用的分级用例（见 README）")
        raw, pre = load_cases(source)
        items = select(raw, level)
        batch.update(source=str(source.resolve()), global_precondition=pre,
                     source_sha256=hashlib.sha256(source.read_bytes()).hexdigest())
        meta["available"] = len(raw)
    batch["cases"] = items
    meta["ids"] = [c["id"] for c in items]
    batch["strategy"] = meta
    return opts, batch


def case_path(root, cid):
    return root / "cases" / safe_name(cid) / "verdict.json"


def explore(root, op, args):
    path = root / "cases.json"
    batch = read(path)
    meta = batch.get("strategy", {})
    if meta.get("level") != "L4" or "stop" in meta:
        raise ValueError("仅允许在尚未结束的 L4 批次中操作")
    items = batch["cases"]
    if any(not case_path(root,c["id"]).exists() for c in items):
        raise ValueError("请先完成当前探索场景的 judge")
    if any(not v.strip() or "\n" in v for v in args):
        raise ValueError("参数不能为空或包含换行")
    if op == "discover":
        if len(args) != 4:
            raise ValueError('discover RUN "功能" "场景" "操作步骤" "可观察预期"')
        if len(items) >= meta["budget"]:
            raise ValueError("探索预算已用完，请 finish")
        module, title, action, expected = args
        if any((c["module"],c["title"]) == (module,title) for c in items):
            raise ValueError("探索场景重复")
        cid = f"EX-{len(items)+1:03d}"
        items.append(make_case(cid,module,title,[action],expected))
        meta["ids"].append(cid)
        print(cid)
    else:
        if not items or len(args) != 2:
            raise ValueError('至少完成一项后执行 finish RUN "停止原因" "未验证范围"')
        meta.update(stop=args[0], gaps=args[1])
    write(path,batch)


def validate(batch, info):
    meta = batch.get("strategy")
    if not meta and "level" not in info:
        return
    if not meta or meta["level"] != info.get("level") or meta["package"] != info["app"]["package"]:
        raise ValueError("等级或目标应用不一致")
    ids = [c["id"] for c in batch["cases"]]
    if not ids or ids != meta["ids"]:
        raise ValueError("批次用例清单为空或不一致")
    level = meta["level"]
    if level == "L4":
        if not meta.get("stop") or not meta.get("gaps") or len(ids) > meta["budget"]:
            raise ValueError("请核对预算并先执行 finish")
    elif level == "L0":
        if ids != ["TC-01"]:
            raise ValueError("L0 只验证接入")
    elif level not in LEVELS or select(batch["cases"],level) != batch["cases"]:
        raise ValueError("分级用例范围错误")


def coverage(batch, findings):
    meta = batch["strategy"]
    rows = findings["cases"]
    if [r["id"] for r in rows] != meta["ids"]:
        raise ValueError("计划与实际结果不一致")
    groups = {}
    for row in rows:
        groups.setdefault(row["module"], Counter())[row["verdict"]] += 1
    return dict(strategy=meta, planned=len(rows),
                executed=sum(r["verdict"] in ("PASS","FAIL") for r in rows),
                modules=groups, counts=findings["counts"])


def render(root, batch):
    findings = read(root/"findings.json")
    stats = coverage(batch,findings)
    write(root/"coverage.json", stats)
    meta = stats["strategy"]
    title = f"{meta['level']} {meta['title']}"
    lines = ["", "## " + title, "",
             f"已判定 {stats['executed']} / {stats['planned']} 个场景（仅统计 PASS、FAIL）。", ""]
    if meta["level"] == "L4":
        lines.extend([f"探索目标：{meta['goal']}", f"已登记场景：{stats['planned']} / 预算 {meta['budget']}",
                      f"停止原因：{meta['stop']}", f"未验证范围：{meta['gaps']}",
                      "仅统计本轮登记的场景，不代表应用整体覆盖率。", ""])
        generated = ["# 探索沉淀的回归候选（复核后再使用）"]
        for c,r in zip(batch["cases"],findings["cases"]):
            if r["verdict"] in ("PASS","FAIL"):
                generated.extend(["",f"## {c['id']} {c['title']}",f"- 模块: {c['module']}",
                                  "- 步骤: "+c["steps"][0],"- 预期结果: "+c["expected"]])
        if len(generated)>1:
            (root/"generated_cases.md").write_text("\n".join(generated),encoding="utf8")
    for module,counts in stats["modules"].items():
        lines.append(f"- {module}　" + " / ".join(f"{k} {v}" for k,v in counts.items()))
    with (root/"summary.md").open("a",encoding="utf8") as f:
        f.write("\n".join(lines)+"\n")
