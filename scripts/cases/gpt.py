"""Session-driven Android testing. No model API or automatic verdicts."""
import json, re, subprocess as sp, sys
from datetime import datetime
from pathlib import Path
from common import safe_name

def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf8")

def adb(*args):
    return sp.check_output(["adb", "-s", serial, *args], timeout=25)

def shell(*args):
    return adb("shell", *args).decode("utf8", "replace").strip()

def script(name, *args):
    return sp.call([sys.executable, str(Path(__file__).with_name(name+".py")), *args])

if len(sys.argv)<3:
    sys.exit("run_gpt.cmd init RUN CASEFILE PACKAGE [SERIAL] | list RUN | snap RUN ID | judge RUN ID PASS/FAIL/BLOCKED ACTUAL | report RUN")
op, name, *args = sys.argv[1:]
if not re.fullmatch("[a-zA-Z0-9_-]+", name):
    sys.exit("Invalid run name")
root = Path("results") / ("gpt_"+name)
info = root/"run_info.json"
cases = root/"cases.json"
if op=="init":
    source, package, *devices = args
    if not re.fullmatch(r"[\w.]+",package):
        sys.exit("Invalid package")
    serial = devices[0] if devices else sp.check_output(["adb","get-serialno"],text=True).strip()
    details = shell("dumpsys","package",package)
    if not shell("pm","path",package).startswith("package:"):
        sys.exit("App missing")
    data = dict(engine="codex",started_at=datetime.now().isoformat(),
        app=dict(package=package,app_name=package.split(".")[-1],
            version_name=re.search(r"versionName=(\S+)",details)[1],
            version_code=re.search(r"versionCode=(\d+)",details)[1]),
        device=dict(serial=serial,model=shell("getprop","ro.product.model"),
            android_release=shell("getprop","ro.build.version.release")))
    root.mkdir(parents=True)
    if script("import_cases",source,"-o",cases):
        sys.exit(1)
    save(info,data)
    sys.exit(0)
data=json.loads(info.read_text(encoding="utf8"))
serial=data["device"]["serial"]
if op=="launch":
    print(shell("monkey","-p",data["app"]["package"],"-c","android.intent.category.LAUNCHER","1"))
    sys.exit(0)
if op=="tap":
    x,y=map(int,args)
    if not any("mCurrentFocus" in line and data["app"]["package"]+"/" in line for line in shell("dumpsys","window").splitlines()):
        sys.exit("Target app not focused")
    shell("input","tap",str(x),str(y))
    sys.exit(0)
if op=="report":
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
    sys.exit(result)
if op=="list":
    print(cases.read_text(encoding="utf8"))
    sys.exit(0)
cid=args[0]
if cid not in [str(c["id"]) for c in json.loads(cases.read_text(encoding="utf8"))["cases"]]:
    sys.exit("Unknown case")
folder=root/"cases"/safe_name(cid)
folder.mkdir(parents=True,exist_ok=True)
if op=="snap":
    png=adb("exec-out","screencap","-p")
    if not png.startswith(b"\x89PNG") or b"IEND" not in png[-12:]:
        sys.exit("Invalid screenshot")
    target=folder/(f"{1+max([int(x.stem) for x in folder.glob('*.png')]+[0]):02d}"+".png")
    target.write_bytes(png)
    print(target)
elif op=="judge":
    _, verdict, actual=args
    screens=sorted(p.name for p in folder.glob("*.png"))
    if verdict not in ("PASS","FAIL","BLOCKED") or not actual.strip() or (not screens and verdict!="BLOCKED"):
        sys.exit("Check verdict, observation and screenshots")
    save(folder/"verdict.json",dict(id=cid,verdict=verdict,actual=actual,screens=screens,
        blocked_at=actual if verdict=="BLOCKED" else ""))
else:
    sys.exit("Unknown command")
