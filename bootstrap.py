"""Preflight for a Codex session. Never launches, installs or clears an app."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from urllib.request import urlopen
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "scripts/cases"))
from device import Device, PACKAGE, check_png, find_adb, locked


def install_adb():
    if os.name != "nt":
        raise ValueError("Install Android SDK Platform-Tools for this OS")
    dest = ROOT / ".tools"
    dest.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        archive = Path(tmp) / "tools.zip"
        with urlopen("https://dl.google.com/android/repository/platform-tools-latest-windows.zip",
                     timeout=60) as src, archive.open("wb") as out:
            shutil.copyfileobj(src, out)
        with ZipFile(archive) as z:
            for name in ("adb.exe", "AdbWinApi.dll", "AdbWinUsbApi.dll"):
                z.extract("platform-tools/" + name, tmp)
        (Path(tmp) / "platform-tools").rename(dest / "platform-tools")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--serial")
    parser.add_argument("--package", default=PACKAGE)
    parser.add_argument("--install-adb", action="store_true", help="download missing Windows ADB into .tools")
    parser.add_argument("--offline", action="store_true", help="only check local project and case import")
    args = parser.parse_args()
    report = dict(status="BLOCKED", python=sys.version.split()[0], checks={})
    checks = report["checks"]
    try:
        for name in ["run_gpt.cmd", "GPT_MODE.md", "scripts/cases/gpt.py", "scripts/cases/verify_run.py"]:
            if not (ROOT / name).is_file():
                raise ValueError(f"Missing {name}. Check repository and main branch.")
        results = ROOT / "results"
        results.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=results) as tmp:
            cases = Path(tmp) / "cases.json"
            subprocess.run([sys.executable, ROOT / "scripts/cases/import_cases.py",
                            ROOT / "testcases/recorder_gpt.md", "-o", cases],
                           check=True, stdout=subprocess.DEVNULL)
            ids = [c["id"] for c in json.loads(cases.read_text(encoding="utf8"))["cases"]]
            if ids != [f"TC-{n:02}" for n in range(1, 6)]:
                raise ValueError("Recorder smoke suite must contain TC-01 through TC-05")
            checks.update(results="writable", recorder_cases=len(ids))
        if args.offline:
            report["status"] = "OFFLINE_OK"
        else:
            if args.install_adb and not os.getenv("ADB_PATH"):
                try:
                    find_adb()
                except ValueError:
                    install_adb()
            checks["adb"] = find_adb()
            dev = Device(args.serial, args.package)
            report.update(dev.describe())
            if locked(dev.shell("dumpsys", "power"), dev.shell("dumpsys", "window", "policy"),
                      dev.shell("dumpsys", "window")):
                raise ValueError("Wake and unlock the device, then retry")
            checks["screenshot"] = check_png(dev.screenshot())
            try:
                checks["ui_nodes"] = sum(1 for _ in dev.tree().iter("node"))
            except Exception as err:
                report["warning"] = "UI tree unavailable, use visual screenshots: " + str(err)
            report["status"] = "READY"
    except Exception as err:
        report["error"] = str(err)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if report["status"] == "BLOCKED" else 0


if __name__ == "__main__":
    sys.exit(main())
