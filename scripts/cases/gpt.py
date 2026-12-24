"""Session-driven Android testing. No model API or automatic verdicts."""
import json, re, subprocess as sp, sys
from datetime import datetime
from pathlib import Path
from common import safe_name
from device import Device, locked
import levels
import os
import time
import xml.etree.ElementTree as ET

os.chdir(Path(__file__).resolve().parents[2])


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf8")

def script(name, *args):
    return sp.call([sys.executable, str(Path(__file__).with_name(name+".py")), *args])

if sys.argv[1:2]==["doctor"]:
    sys.exit(sp.call([sys.executable,"bootstrap.py",*sys.argv[2:]]))
if sys.argv[1:2]==["devices"]:
    from device import find_adb
    sys.exit(sp.call([find_adb(),"devices","-l"]))
def level_command(op, args, root=None):
    try:
        opts, batch = levels.plan(args)
        print(json.dumps(batch["strategy"], ensure_ascii=False, indent=2))
        if op == "plan":
            return
        if root.exists():
            sys.exit("Batch exists. Choose a new name.")
        dev = Device(opts.serial, opts.package)
        if locked(dev.shell("dumpsys","power"), dev.shell("dumpsys","window","policy"),
                  dev.shell("dumpsys","window")):
            sys.exit("Wake and unlock the device, then retry")
        data = dict(engine="codex", level=opts.level, started_at=datetime.now().isoformat(),
                    event_start=dev.event_time(), **dev.describe())
        root.mkdir(parents=True)
        save(root/"cases.json", batch)
        save(root/"run_info.json", data)
        print(root)
    except (OSError, ValueError) as exc:
        sys.exit(str(exc))


if sys.argv[1:2] == ["plan"]:
    level_command("plan", sys.argv[2:])
    sys.exit(0)
if len(sys.argv)<3:
    sys.exit("run_gpt.cmd plan LEVEL PACKAGE | start RUN LEVEL PACKAGE | discover RUN ... | finish RUN ... | init RUN CASEFILE PACKAGE [SERIAL] | list RUN | snap RUN ID | judge RUN ID PASS/FAIL/BLOCKED ACTUAL | report RUN")
op, name, *args = sys.argv[1:]
if not re.fullmatch("[a-zA-Z0-9_-]+", name):
    sys.exit("Invalid run name")
root = Path("results") / ("gpt_"+name)
info = root/"run_info.json"
cases = root/"cases.json"
if op == "start":
    level_command(op, args, root)
    sys.exit(0)
if op=="init":
    source, package, *devices = args
    if len(devices)>1:
        sys.exit("Expected one serial")
    dev=Device(devices[0] if devices else None, package)
    data=dict(engine="codex", started_at=datetime.now().isoformat(),
              event_start=dev.event_time(), **dev.describe())
    if root.exists():
        sys.exit("Batch exists. Choose a new name.")
    root.mkdir(parents=True)
    if script("import_cases",source,"-o",cases):
        sys.exit(1)
    save(info,data)
    print(json.dumps(data,ensure_ascii=False))
    sys.exit(0)
data=json.loads(info.read_text(encoding="utf8"))
serial=data["device"]["serial"]
if op in ("discover", "finish"):
    try:
        levels.explore(root, op, args)
    except ValueError as exc:
        sys.exit(str(exc))
    sys.exit(0)
if data.get("level") == "L4" and op not in ("info","list","verify","report"):
    meta = levels.read(cases)["strategy"]
    if "stop" in meta:
        sys.exit("Exploration closed. Start a new batch.")
    if op not in ("launch","observe","wait"):
        if not meta["ids"] or levels.case_path(root,meta["ids"][-1]).exists():
            sys.exit("Register a new scene with discover before acting.")
        if op in ("snap","snapshot","judge","logcat") and args[:1] != meta["ids"][-1:]:
            sys.exit("Use the current exploration ID.")
if op == "observe":
    if data.get("level") != "L4":
        sys.exit("observe is for L4 only")
    dev = Device(serial, data["app"]["package"])
    dev.require_focus()
    target = root / ("view_" + datetime.now().strftime("%H%M%S_%f") + ".png")
    target.write_bytes(dev.screenshot())
    print(target)
    sys.exit(0)
if op=="verify":
    sys.exit(script("verify_run",root,*args))
if op in ("launch","tap","tap-text","tap-id","swipe","back","wait","snap","snapshot","logcat"):
    dev=Device(serial,data["app"]["package"])
    if op=="launch":
        print(dev.shell("monkey","-p",dev.package,"-c","android.intent.category.LAUNCHER","1"))
        sys.exit(0)
    if op=="wait":
        seconds=float(args[0])
        if not 0<=seconds<=60:
            sys.exit("Wait must be 0 to 60 seconds")
        time.sleep(seconds)
        sys.exit(0)
    if op in ("tap","tap-text","tap-id","swipe","back"):
        dev.require_focus()
        if op=="tap":
            dev.tap(*map(int,args))
        elif op in ("tap-text","tap-id"):
            from device import point
            dev.tap(*point(dev.tree(),op,args[0]))
        elif op=="swipe":
            x,y,u,v=map(int,args)
            dev.shell("input","swipe",x,y,u,v,350)
        else:
            dev.shell("input","keyevent","4")
        sys.exit(0)
if op=="report":
    batch = levels.read(cases)
    try:
        levels.validate(batch, data)
    except ValueError as exc:
        sys.exit(str(exc))
    result=script("check_cases","--cases",cases,"--out",root,"--verify","0","--app-id",data["app"]["package"])
    summary=root/"summary.md"
    if result in (0,2) and summary.exists():
        lines=["","## GPT 实测记录",""]
        for f in sorted(root.glob("cases/*/verdict.json")):
            v=json.loads(f.read_text(encoding="utf8"))
            links=" · ".join(f"[截图 {Path(n).stem}](cases/{f.parent.name}/{n})" for n in v["screens"])
            lines.extend([f"**{v['id']}** {v['actual']}", "",links,""])
        notes=root/"notes.md"
        if notes.exists():
            lines.append(notes.read_text(encoding="utf8"))
        with summary.open("a",encoding="utf8") as out:
            out.write("\n".join(lines))
        if "strategy" in batch:
            levels.render(root, batch)
    sys.exit(result)
if op=="info":
    print(info.read_text(encoding="utf8"))
    sys.exit(0)
if op=="list":
    print(cases.read_text(encoding="utf8"))
    sys.exit(0)
cid=args[0]
if cid not in [str(c["id"]) for c in json.loads(cases.read_text(encoding="utf8"))["cases"]]:
    sys.exit("Unknown case")
folder=root/"cases"/safe_name(cid)
folder.mkdir(parents=True,exist_ok=True)
if op in ("snap","snapshot"):
    dev.require_focus()
    png=dev.screenshot()
    target=folder/(f"{1+max([int(x.stem) for x in folder.glob('*.png')]+[0]):02d}"+".png")
    target.write_bytes(png)
    print(target)
    if op=="snapshot":
        try:
            tree=dev.tree()
            if not any(n.get("package")==dev.package for n in tree.iter("node")):
                raise ValueError("Stale UI tree, inspect PNG instead")
            ET.ElementTree(tree).write(target.with_suffix(".xml"),encoding="utf-8")
            for node in tree.iter("node"):
                if node.get("package")==dev.package and node.get("clickable")=="true":
                    print(*(node.get(k,"") for k in ("resource-id","content-desc","bounds")))
        except Exception as err:
            print("UI tree unavailable, inspect PNG:",err,file=sys.stderr)
elif op in ("judge","logcat"):
    if op=="judge" and (folder/"verdict.json").exists():
        sys.exit("Already judged. Use a new batch for retest.")
    if data.get("event_start"):
        try:
            device=Device(serial,data["app"]["package"])
            errors=device.errors(data["event_start"])
            with (folder/"device-errors.txt").open("a",encoding="utf8") as log:
                if errors:
                    log.write(errors+"\n")
            print("Device events:", errors or "none")
            if op=="judge":
                data["event_start"]=device.event_time()
            save(info,data)
        except Exception as err:
            print("WARNING: device events unavailable:",err,file=sys.stderr)
            (folder/"events-unavailable.txt").write_text(str(err),encoding="utf8")
    if op=="logcat":
        sys.exit(0)

    _, verdict, actual=args
    screens=sorted(p.name for p in folder.glob("*.png"))
    if verdict not in ("PASS","FAIL","BLOCKED") or not actual.strip() or (not screens and verdict!="BLOCKED"):
        sys.exit("Check verdict, observation and screenshots")
    save(folder/"verdict.json",dict(id=cid,verdict=verdict,actual=actual,screens=screens,
        blocked_at=actual if verdict=="BLOCKED" else ""))
else:
    sys.exit("Unknown command")
