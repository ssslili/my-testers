"""Send one UI input action to the phone from Python (works also where a shell
tool cannot reach adb directly).

Usage:
  python scripts/android/input.py tap X Y
  python scripts/android/input.py swipe X1 Y1 X2 Y2 [duration_ms]
  python scripts/android/input.py key BACK|HOME|ENTER|KEYCODE_*
"""
import subprocess
import sys
import time
import os


def adb(*args):
    r = subprocess.run(["adb", *args], capture_output=True, timeout=30)
    return r


def main(argv=None):
    a = sys.argv[1:] if argv is None else argv
    if len(a) >= 3 and a[0] == "tap":
        cmd = ["shell", "input", "tap", a[1], a[2]]
    elif len(a) >= 5 and a[0] == "swipe":
        cmd = ["shell", "input", "swipe", a[1], a[2], a[3], a[4]]
        if len(a) >= 6:
            cmd.append(a[5])
    elif len(a) >= 2 and a[0] == "key":
        key = a[1].upper()
        if not key.startswith("KEYCODE_"):
            key = "KEYCODE_" + key
        cmd = ["shell", "input", "keyevent", key]
    else:
        print(__doc__)
        return 2
    r = adb(*cmd)
    log = os.environ.get("ECR_ACTION_LOG")
    if log:
        try:
            with open(log, "a", encoding="utf-8") as f:
                f.write(f"{int(time.time())}\tadb\tshell\tinput\t" + "\t".join(a) + "\n")
        except OSError:
            pass
    print(f"done: input {' '.join(a)} (exit {r.returncode})")
    return 0 if r.returncode == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
