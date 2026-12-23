"""Auto-responder for the second phone (peer) during dual-device test cases.

Usage:
  python scripts/android/peer.py --serial PEER_SERIAL --policy accept|accept_calls|reject
         [--stop-file PATH] [--log PATH] [--interval 1.0] [--timeout 1500]

Polls the peer phone's UI tree and clicks the matching button:
  accept        Accept / 接受 on XLink pairing / chat request dialogs (does not answer calls)
  accept_calls  Also answers incoming calls (Accept / Answer / 接听)
  reject        Reject / Decline / 拒绝 / 拒接 on pairing requests and incoming calls

Writes one line per action to --log and stdout. Exits when --stop-file appears or timeout.
Never touches the main test phone (every adb call uses `-s PEER_SERIAL`).
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

ACCEPT_CHAT = {"accept", "接受"}
ANSWER_CALL = {"answer", "accept", "接听", "接受"}
REJECT_ANY = {"reject", "decline", "拒绝", "拒接", "挂断", "hang up"}
CALL_HINTS = ("ringing", "incoming call", "响铃", "来电", "voice call")


def find_adb():
    exe = os.environ.get("ECR_REAL_ADB") or shutil.which("adb") or "adb"
    if os.name == "nt" and exe.startswith("/"):
        m = re.match(r"^/([A-Za-z])/(.*)$", exe)
        if m:
            exe = m.group(1).upper() + ":\\" + m.group(2).replace("/", "\\")
    return exe


ADB = find_adb()


def adb(serial, *args, timeout=20):
    env = dict(os.environ)
    env.pop("ANDROID_SERIAL", None)  # -s must win even when main device env is set
    try:
        return subprocess.run([ADB, "-s", serial, *args], capture_output=True, timeout=timeout,
                              env=env, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return None


def squeeze(s):
    return re.sub(r"\s+", " ", str(s or "")).strip()


def parse_nodes(xml):
    """Return (nodes, screen_text) from a uiautomator XML dump."""
    nodes = []
    texts = []
    idx = xml.find("<")
    if idx < 0:
        return nodes, ""
    try:
        root = ET.fromstring(xml[idx:])
    except ET.ParseError:
        return nodes, ""
    for n in root.iter("node"):
        text = squeeze(n.get("text"))
        desc = squeeze(n.get("content-desc"))
        if text:
            texts.append(text)
        label = text or desc
        b = re.findall(r"-?\d+", n.get("bounds", ""))
        if label and len(b) == 4:
            x1, y1, x2, y2 = map(int, b)
            if x2 > x1 and y2 > y1:
                nodes.append({
                    "label": label,
                    "text": text,
                    "desc": desc,
                    "cx": (x1 + x2) // 2,
                    "cy": (y1 + y2) // 2,
                })
    return nodes, " ".join(texts)


def dump_screen(serial):
    r = adb(serial, "shell", "uiautomator", "dump", "/data/local/tmp/peer_ui.xml")
    if r is None or r.returncode != 0:
        return [], ""
    r = adb(serial, "exec-out", "cat", "/data/local/tmp/peer_ui.xml")
    if r is None or r.returncode != 0:
        return [], ""
    return parse_nodes(r.stdout.decode("utf-8", "replace"))


def choose_click(nodes, screen_text, policy):
    """Pick (label, cx, cy) to click for this screen, or None."""
    low = screen_text.lower()
    is_call = any(h in low for h in CALL_HINTS) or any(
        n["label"].strip().lower() in ("answer", "decline", "接听", "拒接") for n in nodes)
    wanted = set()
    if policy == "reject":
        wanted = REJECT_ANY
    elif policy == "accept_calls":
        wanted = ACCEPT_CHAT | ANSWER_CALL
    elif policy == "accept":
        if is_call:
            return None  # leave incoming calls ringing unless policy is accept_calls
        wanted = ACCEPT_CHAT
    for n in nodes:
        for key in ("label", "text", "desc"):
            v = n.get(key, "").strip().lower()
            if v in wanted:
                return n["label"], n["cx"], n["cy"]
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(description="Auto-responder for the peer phone")
    ap.add_argument("--serial", required=True)
    ap.add_argument("--policy", required=True, choices=["accept", "accept_calls", "reject"])
    ap.add_argument("--stop-file", default="")
    ap.add_argument("--log", default="")
    ap.add_argument("--interval", type=float, default=1.0)
    ap.add_argument("--timeout", type=int, default=1500)
    args = ap.parse_args(argv)

    log_path = Path(args.log) if args.log else None
    stop_path = Path(args.stop_file) if args.stop_file else None

    def log(msg):
        line = f"{time.strftime('%H:%M:%S')} {msg}"
        print(line, flush=True)
        if log_path:
            try:
                with open(log_path, "a", encoding="utf-8") as f:
                    f.write(line + "\n")
            except OSError:
                pass

    adb(args.serial, "shell", "input", "keyevent", "KEYCODE_WAKEUP", timeout=10)
    log(f"peer watcher started: serial={args.serial} policy={args.policy}")
    deadline = time.time() + args.timeout
    last = None
    while time.time() < deadline:
        if stop_path and stop_path.exists():
            break
        nodes, screen_text = dump_screen(args.serial)
        if nodes:
            pick = choose_click(nodes, screen_text, args.policy)
            if pick:
                label, cx, cy = pick
                now_key = (label, cx, cy, int(time.time() / 3))
                if now_key != last:
                    r = adb(args.serial, "shell", "input", "tap", str(cx), str(cy), timeout=15)
                    log(f"tap {label!r} at ({cx},{cy}) exit={getattr(r, 'returncode', '?')}")
                    last = now_key
                    time.sleep(1.5)
                    continue
        time.sleep(args.interval)
    log("peer watcher stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
