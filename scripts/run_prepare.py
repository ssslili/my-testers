"""Read the APK and the phone before a test run, then write run_info.json.

Usage:
  python scripts/run_prepare.py app.apk --out results/<run> --mode cases|new|persona
         [--label <run name>] [--input <testcase file>] [--print-appid] [--allow-no-device]

--print-appid prints ONLY the package id on stdout (for `for /f` in run_test.cmd);
the human summary goes to stderr in that case.
Exit codes: 0 ok, 1 bad arguments / APK unreadable, 2 phone not connected or unauthorized.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def die(msg, code=1):
    print(msg, file=sys.stderr)
    sys.exit(code)


def version_key(name):
    parts = re.split(r"(\d+)", name)
    return [int(p) if p.isdigit() else p for p in parts]


def find_aapt2():
    candidates = []
    homes = [os.environ.get("ANDROID_HOME"), os.environ.get("ANDROID_SDK_ROOT")]
    for home in homes:
        if not home:
            continue
        bt = Path(home) / "build-tools"
        if bt.is_dir():
            for d in bt.iterdir():
                for exe in ("aapt2.exe", "aapt2"):
                    p = d / exe
                    if p.is_file():
                        candidates.append((version_key(d.name), p))
    if candidates:
        candidates.sort(key=lambda x: x[0])
        return str(candidates[-1][1])
    for name in ("aapt2", "aapt2.exe"):
        p = shutil.which(name)
        if p:
            return p
    return None


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_badging(text):
    info = {}
    m = re.search(r"package: name='([^']*)'\s+versionCode='([^']*)'\s+versionName='([^']*)'", text)
    if m:
        info["package"] = m.group(1)
        info["version_code"] = m.group(2)
        info["version_name"] = m.group(3)
    if "package" not in info:
        m = re.search(r"package: name='([^']*)'", text)
        if m:
            info["package"] = m.group(1)
    label = re.search(r"^application-label:'(.*)'\s*$", text, re.M)
    if label:
        info["app_name"] = label.group(1)
    else:
        label = re.search(r"^application-label-[^:]*:'(.*)'\s*$", text, re.M)
        if label:
            info["app_name"] = label.group(1)
    for key, regex in (
        ("min_sdk", r"^sdkVersion:'(\d+)'"),
        ("target_sdk", r"^targetSdkVersion:'(\d+)'"),
        ("launchable_activity", r"^launchable-activity: name='([^']*)'"),
    ):
        m = re.search(regex, text, re.M)
        if m:
            info[key] = m.group(1)
    return info


def main_activity(apk, aapt2, package):
    """First <activity> declared in the manifest (used when no enabled launcher alias exists)."""
    try:
        r = subprocess.run([aapt2, "dump", "xmltree", str(apk), "--file", "AndroidManifest.xml"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=60, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    if r.returncode != 0:
        return ""
    in_activity = False
    for line in r.stdout.splitlines():
        m = re.match(r"\s*E: (activity|activity-alias)\b", line)
        if m:
            in_activity = m.group(1) == "activity"
            continue
        if in_activity:
            if re.match(r"\s*E: ", line):
                in_activity = False
                continue
            m = re.search(r'A: [^"]*:name\([^)]*\)="([^"]+)"', line)
            if m:
                name = m.group(1)
                if name.startswith("."):
                    name = package + name
                elif "." not in name:
                    name = package + "." + name
                return name
    return ""


def apk_info(apk):
    aapt2 = find_aapt2()
    if not aapt2:
        die("[预检] 找不到 aapt2：请检查 ANDROID_HOME（如 E:\\SDK）下的 build-tools")
    try:
        r = subprocess.run([aapt2, "dump", "badging", str(apk)], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=60, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as e:
        die(f"[预检] 无法执行 aapt2: {e}")
    if r.returncode != 0 or not r.stdout:
        die(f"[预检] aapt2 无法解析 APK: {r.stderr.strip()[:300]}")
    info = parse_badging(r.stdout)
    if not info.get("package"):
        die("[预检] APK 中没有读到包名，文件可能不是有效的 APK")
    if not info.get("launchable_activity"):
        act = main_activity(apk, aapt2, info["package"])
        if act:
            info["main_activity"] = act
    info.update({
        "path": str(Path(apk).resolve()),
        "size": os.path.getsize(apk),
        "sha256": sha256_file(apk),
        "aapt2": aapt2,
    })
    return info


def adb_run(*args, timeout=10):
    exe = shutil.which("adb") or "adb"
    try:
        return subprocess.run([exe, *args], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=timeout, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return None


def device_props(serial):
    info = {"connected": True, "serial": serial}
    for key, prop in (("model", "ro.product.model"), ("android_release", "ro.build.version.android_release"),
                      ("android_sdk", "ro.build.version.sdk")):
        if key == "android_release":
            prop = "ro.build.version.release"
        p = adb_run("-s", serial, "shell", "getprop", prop)
        if p and p.returncode == 0:
            info[key] = p.stdout.strip()
    return info


def device_info():
    """Return (main_device, peer_device_or_None).

    One device online: main = that device, no peer (single-device flow unchanged).
    Two+ devices: first online is main, second is peer; override with env
    MAIN_SERIAL / PEER_SERIAL.
    """
    r = adb_run("devices")
    if r is None or r.returncode != 0:
        return {"connected": False, "reason": "adb 不可用"}, None
    online, other = [], None
    for line in r.stdout.splitlines()[1:]:
        parts = line.split()
        if len(parts) < 2:
            continue
        serial, state = parts[0], parts[1]
        if state == "device":
            online.append(serial)
        elif other is None:
            other = (serial, state)
    if not online:
        if other:
            state = other[1]
            reason = {"unauthorized": "设备未授权（请在手机上点允许 USB 调试）",
                      "offline": "设备离线"}.get(state, "未找到 USB 设备")
            return {"connected": False, "serial": other[0], "state": state, "reason": reason}, None
        return {"connected": False, "reason": "未找到 USB 设备"}, None
    env_main = os.environ.get("MAIN_SERIAL") or os.environ.get("ADB_SERIAL") or ""
    env_peer = os.environ.get("PEER_SERIAL") or ""
    if env_main and env_main not in online:
        return {"connected": False, "reason": f"MAIN_SERIAL={env_main} 不在线（在线: {', '.join(online)}）"}, None
    if env_peer and env_peer not in online:
        return {"connected": False, "reason": f"PEER_SERIAL={env_peer} 不在线（在线: {', '.join(online)}）"}, None
    if env_main:
        main_serial = env_main
    else:
        candidates = [s for s in online if s != env_peer]
        main_serial = candidates[0] if candidates else online[0]
    peer_serial = env_peer or next((s for s in online if s != main_serial), "")
    main = device_props(main_serial)
    main["role"] = "main"
    main["online_count"] = len(online)
    main["online_serials"] = online
    peer = None
    if peer_serial and peer_serial != main_serial:
        peer = device_props(peer_serial)
        peer["role"] = "peer"
    return main, peer


def git_commit():
    try:
        r = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=str(REPO),
                           capture_output=True, text=True, timeout=10, stdin=subprocess.DEVNULL)
        return r.stdout.strip()
    except Exception:
        return ""


def main(argv=None):
    ap = argparse.ArgumentParser(description="APK/device preflight and run_info.json writer")
    ap.add_argument("apk", help="APK path (app.apk)")
    ap.add_argument("--out", help="run directory; run_info.json is written there")
    ap.add_argument("--mode", default="persona", choices=["cases", "new", "persona"])
    ap.add_argument("--label", default="")
    ap.add_argument("--input", default="", help="testcase source file (cases mode)")
    ap.add_argument("--print-appid", action="store_true", help="print only the package id on stdout")
    ap.add_argument("--allow-no-device", action="store_true")
    args = ap.parse_args(argv)

    apk = Path(args.apk)
    if not apk.is_file():
        die(f"[预检] 找不到 APK: {apk}")
    app = apk_info(apk)
    device, peer = device_info()
    if not device.get("connected") and not args.allow_no_device:
        die(f"[预检] 手机不可用: {device.get('reason', '未知')}\n"
            f"        请确认 USB 已连接且 adb devices 显示 device", 2)

    settings = {}
    for key in ("MODEL", "LOCALE", "THEME", "FONT_SCALE", "MAX_TURNS", "CASE_TURNS", "VERIFY",
                "BRIEF", "CLEAR_DATA", "NO_GRANT", "MAP"):
        if os.environ.get(key):
            settings[key] = os.environ[key]

    input_info = {}
    if args.input:
        p = Path(args.input)
        if not p.is_file():
            die(f"[预检] 找不到输入文件: {p}")
        input_info = {"path": str(p.resolve()), "sha256": sha256_file(p)}

    run_info = {
        "mode": args.mode,
        "label": args.label,
        "started_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "app": app,
        "device": device,
        "peer_device": peer,
        "settings": settings,
        "repo_commit": git_commit(),
    }
    if input_info:
        run_info["input"] = input_info
    if args.out:
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        info_path = out / "run_info.json"
        old = {}
        if info_path.is_file():
            try:
                old = json.loads(info_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                old = {}
        merged = dict(old)
        merged.update(run_info)
        info_path.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")

    summary = (f"[预检] 应用: {app.get('app_name', '?')}  包名: {app.get('package')}  "
               f"版本: {app.get('version_name', '?')}({app.get('version_code', '?')})\n"
               f"[预检] 主设备: {device.get('model', '?')} (Android {device.get('android_release', '?')}, "
               f"serial {device.get('serial', '?')})")
    if peer:
        summary += (f"\n[预检] 对端设备: {peer.get('model', '?')} (Android {peer.get('android_release', '?')}, "
                    f"serial {peer.get('serial', '?')}) —— 标有对端策略的双机用例会自动操作对端")
        if device.get("online_count", 0) > 2:
            summary += ("\n[预检] 在线设备较多，默认取前两台；可用 set MAIN_SERIAL= / set PEER_SERIAL= 指定")
    else:
        summary += "\n[预检] 未检测到第二台设备：需要双机的用例会自动跳过（BLOCKED）"
    if args.print_appid:
        print(summary, file=sys.stderr)
        print(app["package"])
    else:
        print(summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())
