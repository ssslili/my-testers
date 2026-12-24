"""Local Android discovery and device-scoped operations. Standard library only."""
import os
import re
import shutil
import subprocess as sp
import xml.etree.ElementTree as ET
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = "com.android.soundrecorder"


def find_adb():
    exe = "adb.exe" if os.name == "nt" else "adb"
    if os.getenv("ADB_PATH"):
        path = Path(os.environ["ADB_PATH"])
        if not path.is_file():
            raise ValueError("ADB_PATH does not point to a file")
        return str(path.resolve())
    sdk = [Path(os.environ[k]) for k in ("ANDROID_HOME", "ANDROID_SDK_ROOT") if os.getenv(k)]
    defaults = [Path(os.getenv("LOCALAPPDATA", str(Path.home()))) / "Android/Sdk",
                Path.home() / "Android/Sdk", Path.home() / "Library/Android/sdk", ROOT / ".tools"]
    paths = [p / "platform-tools" / exe for p in sdk]
    if shutil.which(exe):
        paths.append(Path(shutil.which(exe)))
    paths.extend(p / "platform-tools" / exe for p in defaults)
    for p in paths:
        if p.is_file():
            return str(p.resolve())
    raise ValueError("ADB missing: install Android SDK Platform-Tools or run python bootstrap.py --install-adb on Windows")


def select_device(output, serial=None):
    devices = {r[0]: r[1] for line in output.splitlines()
               if len(r := line.split()) >= 2 and r[0] not in ("List", "*")}
    if not devices:
        raise ValueError("No device. Connect a USB data cable and enable USB debugging.")
    if not serial:
        if len(devices) != 1:
            raise ValueError("Multiple devices. Specify --serial: " + ", ".join(devices))
        serial = next(iter(devices))
    if devices.get(serial) != "device":
        raise ValueError(f"{serial}: {devices.get(serial, 'not connected')}. Unlock phone, authorize USB and reconnect.")
    return serial


def locked(power, policy, windows):
    return ("mWakefulness=Asleep" in power or "isStatusBarKeyguard=true" in windows
            or any(line.strip() in ("showing=true", "inputRestricted=true")
                   for line in policy.partition("KeyguardServiceDelegate")[2].splitlines()))


def point(tree, kind, value):
    attr = "resource-id" if kind == "tap-id" else "text"
    nodes = [n for n in tree.iter("node") if n.get("enabled") != "false" and
             (n.get(attr) == value or (kind == "tap-text" and n.get("content-desc") == value))]
    if len(nodes) != 1:
        raise ValueError(f"Expected exactly one enabled match, got {len(nodes)}. Inspect snapshot.")
    x, y, u, v = map(int, re.findall(r"-?\d+", nodes[0].get("bounds", "")))
    if x < 0 or y < 0 or x >= u or y >= v:
        raise ValueError("Invalid bounds")
    return (x + u) // 2, (y + v) // 2


def check_png(b):
    import struct
    import zlib
    if not b.startswith(b"\x89PNG\r\n\x1a\n") or b[12:16] != b"IHDR":
        raise ValueError("Invalid PNG header")
    pos, pixels = 8, False
    while pos + 12 <= len(b):
        size = struct.unpack(">I", b[pos:pos+4])[0]
        end = pos + 8 + size
        if end + 4 > len(b) or zlib.crc32(b[pos+4:end]) != int.from_bytes(b[end:end+4], "big"):
            raise ValueError("Damaged PNG")
        tag = b[pos+4:pos+8]
        pixels |= tag == b"IDAT" and size > 0
        pos = end + 4
        if tag == b"IEND" and pixels and pos == len(b):
            return struct.unpack(">II", b[16:24])
    raise ValueError("Incomplete PNG")


class Device:
    def __init__(self, serial, package):
        if not re.fullmatch(r"[A-Za-z][\w]*(?:\.[A-Za-z][\w]*)+", package):
            raise ValueError("Invalid Android package")
        self.package = package
        self.exe = find_adb()
        self.serial = select_device(sp.check_output([self.exe, "devices"], timeout=15).decode(), serial)

    def adb(self, *args):
        return sp.check_output([self.exe, "-s", self.serial, *map(str, args)], timeout=25)

    def shell(self, *args):
        return self.adb("shell", *args).decode("utf8", "replace").strip()

    def describe(self):
        if not self.shell("pm", "path", self.package).startswith("package:"):
            options = [s for s in self.shell("pm", "list", "packages").splitlines() if "record" in s.lower()]
            raise ValueError(f"{self.package} missing. Check package and user profile. Candidates: {options}")
        details = self.shell("dumpsys", "package", self.package)
        def field(name):
            m = re.search(name + r"=(\S+)", details)
            return m[1] if m else "unknown"
        return dict(app=dict(package=self.package, app_name=self.package.split(".")[-1],
                             version_name=field("versionName"), version_code=field("versionCode")),
                    device=dict(serial=self.serial, model=self.shell("getprop", "ro.product.model"),
                                android_release=self.shell("getprop", "ro.build.version.release"),
                                display=self.shell("wm", "size")))

    def require_focus(self):
        if not any("mCurrentFocus" in s and self.package + "/" in s
                   for s in self.shell("dumpsys", "window").splitlines()):
            raise ValueError("Target not focused. Check lock, permission prompt or foreground app.")

    def screenshot(self):
        b = self.adb("exec-out", "screencap", "-p")
        check_png(b)
        return b

    def tree(self):
        path = "/data/local/tmp/gpt-" + uuid4().hex + ".xml"
        try:
            self.shell("uiautomator", "dump", path)
            return ET.fromstring(self.adb("exec-out", "cat", path))
        finally:
            self.shell("rm", "-f", path)

    def tap(self, x, y):
        self.require_focus()
        self.shell("input", "tap", int(x), int(y))

    def event_time(self):
        return self.shell("date", "'+%m-%d %H:%M:%S.000'")

    def errors(self, since):
        if not re.fullmatch(r"\d\d-\d\d \d\d:\d\d:\d\d\.\d{3}", since):
            raise ValueError("Invalid device timestamp")
        data = self.adb("logcat", "-b", "events", "-d", "-T", since,
                        "am_crash:I", "am_anr:I", "*:S").decode("utf8", "replace")
        return "\n".join(s for s in data.splitlines() if self.package in s and
                         ("am_crash" in s or "am_anr" in s))
