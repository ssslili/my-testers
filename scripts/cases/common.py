"""Shared helpers for the case-driven and new-user test flows."""
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPTS = REPO / "scripts"
SHIM = REPO / "scripts" / "android" / "shim"
SEVERITIES = ("blocker", "major", "minor", "cosmetic")


def now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def safe_name(s):
    s = re.sub(r'[\\/:*?"<>|\s]+', "_", str(s)).strip("._")
    return s or "case"


def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _real_adb():
    exe = os.environ.get("ECR_REAL_ADB") or ""
    if os.name == "nt" and exe.startswith("/"):
        m = re.match(r"^/([A-Za-z])/(.*)$", exe)
        if m:
            exe = m.group(1).upper() + ":\\" + m.group(2).replace("/", "\\")
    if os.name == "nt" and exe and not Path(exe).exists() and Path(exe + ".exe").exists():
        exe += ".exe"
    if not exe or (os.name == "nt" and not Path(exe).exists()):
        exe = shutil.which("adb") or shutil.which("adb.exe") or exe or "adb"
    return exe


def adb(*args, timeout=60):
    """Run adb and return a result-like object (stdout/stderr text)."""
    class R:
        stdout = ""
        stderr = ""
        returncode = 1
    try:
        r = subprocess.run([_real_adb(), *args], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout, stdin=subprocess.DEVNULL)
        return r
    except (OSError, subprocess.TimeoutExpired) as e:
        out = R()
        out.stderr = str(e)
        return out


def claude_binary():
    env = os.environ.get("CLAUDE_BIN")
    if env:
        return env
    exe = shutil.which("claude") or shutil.which("claude.cmd") or "claude"
    # On Windows npm installs a claude.CMD shim that goes through cmd.exe, which
    # cannot use a UNC working directory and silently falls back to C:\Windows.
    # Use the real claude.exe next to the shim instead.
    p = Path(exe)
    if os.name == "nt" and p.suffix.lower() in (".cmd", ".bat"):
        real = p.parent / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / "claude.exe"
        if real.is_file():
            return str(real)
    return exe


def drive_path(path):
    r"""Convert a UNC path (\\server\share\...) to its mapped drive form when possible."""
    raw = str(path)
    if os.name != "nt" or not raw.startswith("\\\\"):
        return raw
    try:
        r = subprocess.run(["net", "use"], capture_output=True, text=True,
                           encoding="gbk", errors="replace", timeout=10, stdin=subprocess.DEVNULL)
        unc = os.path.normcase(raw.rstrip("\\"))
        best = None
        for line in (r.stdout or "").splitlines():
            m = re.search(r"([A-Za-z]):\s+(\\\\[^\s]+)", line)
            if not m:
                continue
            drive, share = m.group(1).upper(), os.path.normcase(m.group(2).rstrip("\\"))
            if unc == share or unc.startswith(share + "\\"):
                if best is None or len(share) > len(best[1]):
                    best = (drive, share)
        if best:
            drive, share = best
            trimmed = raw.rstrip("\\")
            rest = trimmed[len(share):] if len(trimmed) > len(share) else ""
            return (drive + ":" + rest) if rest else (drive + ":\\")
    except Exception:
        pass
    return raw


def run_claude(prompt, out_json, err_file, max_turns, model=None, extra_env=None,
               cwd=None, timeout=7200, use_shim=True):
    """Run `claude -p` unattended; stdout -> out_json, stderr -> err_file. Returns exit code."""
    exe = claude_binary()
    env = dict(os.environ)
    if extra_env:
        env.update(extra_env)
    if use_shim:
        env["PATH"] = str(SHIM) + os.pathsep + env.get("PATH", "")
    # Keep the agent away from this operator's own Claude memory/skills/hooks: the
    # project memory tells it to redirect every command to files (an operator-side
    # DLP workaround), which doubles its turns and leaves junk files in results/.
    if env.get("LLM_BASE_URL") and not env.get("CLAUDE_CONFIG_DIR"):
        cfg = Path(out_json).parent / ".claude-config"
        cfg.mkdir(parents=True, exist_ok=True)
        env["CLAUDE_CONFIG_DIR"] = str(cfg)
    model = model or os.environ.get("MODEL") or "sonnet"
    cmd = [exe, "-p", prompt, "--model", model, "--max-turns", str(max_turns),
           "--output-format", "json", "--permission-mode", "bypassPermissions"]
    if os.environ.get("CLAUDE_DEBUG_FILE"):
        cmd += ["--debug-file", os.environ["CLAUDE_DEBUG_FILE"]]
    Path(out_json).parent.mkdir(parents=True, exist_ok=True)
    workdir = drive_path(str(cwd or REPO))
    with open(out_json, "w", encoding="utf-8") as fo, open(err_file, "w", encoding="utf-8") as fe:
        try:
            p = subprocess.run(cmd, stdout=fo, stderr=fe, env=env, cwd=workdir, timeout=timeout,
                               stdin=subprocess.DEVNULL)
            return p.returncode
        except FileNotFoundError:
            fe.write(f"claude not found: {exe}\n")
            return 127
        except subprocess.TimeoutExpired:
            fe.write(f"timeout after {timeout}s\n")
            return 124


def classify_agent(out_json, err_file):
    """(status, details) from scripts/agent_status.py; never raises."""
    try:
        if str(SCRIPTS) not in sys.path:
            sys.path.insert(0, str(SCRIPTS))
        import agent_status
        return agent_status.classify(str(out_json), str(err_file))
    except Exception as e:  # pragma: no cover - status must never break a run
        return "error", {"detail": str(e)}


def update_run_info(out_dir, extra):
    path = Path(out_dir) / "run_info.json"
    info = read_json(path, default={}) or {}
    info.update(extra)
    path.write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
