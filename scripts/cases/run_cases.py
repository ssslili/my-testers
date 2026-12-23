"""Run every imported test case one by one, each in its own agent session.

Usage (called by run_agent.sh with the LLM env already set):
  python scripts/cases/run_cases.py --cases-json results/<run>/cases.json --out results/<run>
         --app-id PKG --persona RUN_NAME [--turns 60] [--verify 1] [--clean-between 1]

Each case gets its own folder results/<run>/cases/<id>/ with screenshots, the
case agent output and verdict.json. After all cases check_cases.py validates
evidence and writes summary.md. Aborts the remaining cases on auth/credit errors.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import REPO, adb, classify_agent, now, read_json, run_claude, safe_name, update_run_info  # noqa: E402
from check_cases import rel_to_repo  # noqa: E402

ABORT_STATUSES = ("auth", "credit", "usage_limit", "no_output")


def clear_logs():
    adb("logcat", "-c")
    adb("logcat", "-b", "crash", "-c")
    adb("logcat", "-b", "events", "-c")


def capture_errors(case_dir, app_id):
    crash = adb("logcat", "-b", "crash", "-d").stdout
    events = adb("logcat", "-b", "events", "-d").stdout
    lines = ["=== crash ==="]
    for l in crash.splitlines():
        if l.strip() and not l.strip().startswith("---"):
            lines.append(l.rstrip())
    lines.append("=== events ===")
    for l in events.splitlines():
        if ("am_anr" in l or "am_crash" in l) and (not app_id or app_id in l):
            lines.append(l.rstrip())
    (case_dir / "device-errors.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def wake_screen():
    """Keep the device awake/unlocked: taps are dropped and screenshots freeze if the screen sleeps."""
    adb("shell", "svc", "power", "stayon", "true")
    adb("shell", "settings", "put", "system", "screen_off_timeout", "1800000")
    adb("shell", "input", "keyevent", "KEYCODE_WAKEUP")
    adb("shell", "wm", "dismiss-keyguard")


def launch_app(app_id, main_activity=""):
    wake_screen()
    adb("shell", "am", "force-stop", app_id)
    if main_activity:
        # explicit start also works when the launcher alias is disabled (fresh XLink)
        adb("shell", "am", "start", "-n", f"{app_id}/{main_activity}")
    else:
        adb("shell", "monkey", "-p", app_id, "-c", "android.intent.category.LAUNCHER", "1")
    time.sleep(3)
    wake_screen()
    time.sleep(1)


def settings_text():
    parts = []
    if os.environ.get("DEVICE"):
        parts.append(f"Device: {os.environ['DEVICE']}")
    if os.environ.get("LOCALE"):
        parts.append(f"language {os.environ['LOCALE']}")
    if os.environ.get("THEME"):
        parts.append(f"theme {os.environ['THEME']}")
    if os.environ.get("FONT_SCALE"):
        parts.append(f"font scale x{os.environ['FONT_SCALE']}")
    return (", ".join(parts) + ".") if parts else ""


PEER_NEEDS = ("accept", "accept_calls", "reject")


def normalize_policy(v):
    v = str(v or "").strip().lower()
    return {
        "接受": "accept", "accept_chat": "accept", "accept chat": "accept",
        "接听": "accept_calls", "answer": "accept_calls",
        "拒绝": "reject", "decline": "reject",
        "忽略": "ignore", "none": "ignore", "": "",
    }.get(v, v)


def write_payload(case, case_dir, app_info, global_pre):
    case_dir.mkdir(parents=True, exist_ok=True)
    payload = dict(case)
    payload["global_precondition"] = global_pre
    payload["app"] = {k: app_info.get(k) for k in ("package", "app_name", "version_name", "version_code") if app_info.get(k)}
    (case_dir / "case.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def auto_block(case, case_dir, app_info, global_pre, reason):
    """Skip a dual-device case without calling the model (no peer phone connected)."""
    cid = str(case.get("id", "?"))
    write_payload(case, case_dir, app_info, global_pre)
    screens = []
    try:
        r = subprocess.run([sys.executable, str(REPO / "scripts" / "android" / "screen.py"), str(case_dir), "01"],
                           capture_output=True, timeout=40, stdin=subprocess.DEVNULL)
        if (case_dir / "01.png").is_file():
            screens = ["01"]
    except Exception:
        pass
    verdict = {
        "id": cid, "verdict": "BLOCKED", "screens": screens, "steps_done": [],
        "blocked_at": "前置条件：需要第二台对端设备",
        "actual": reason, "expected": case.get("expected", ""),
        "note": "未调用模型：自动跳过（检测到需要双机，但未连接对端设备）",
        "issues": [],
    }
    (case_dir / "verdict.json").write_text(json.dumps(verdict, ensure_ascii=False, indent=2), encoding="utf-8")
    (case_dir / "report.md").write_text(
        f"# {cid} {case.get('title', '')} — BLOCKED\n\n- 原因: {reason}\n- 说明: 未调用模型，自动跳过。\n",
        encoding="utf-8")
    meta = {"agent_status": "skipped_no_peer", "exit_code": 0, "finished_at": now(),
            "num_turns": 0, "total_cost_usd": 0}
    (case_dir / "agent-meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")


def start_peer(case_dir, peer_serial, policy, timeout):
    stop = case_dir / ".peer.stop"
    try:
        if stop.exists():
            stop.unlink()
    except OSError:
        pass
    err = open(case_dir / "peer-errors.txt", "w", encoding="utf-8")
    proc = subprocess.Popen(
        [sys.executable, str(REPO / "scripts" / "android" / "peer.py"),
         "--serial", peer_serial, "--policy", policy,
         "--stop-file", str(stop), "--log", str(case_dir / "peer.log"), "--timeout", str(timeout)],
        stdout=err, stderr=err, stdin=subprocess.DEVNULL)
    return proc, stop, err


def stop_peer(proc, stop, err):
    try:
        stop.write_text("stop", encoding="utf-8")
    except OSError:
        pass
    if proc is not None:
        try:
            proc.wait(timeout=3)
        except Exception:
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
    if err is not None:
        try:
            err.close()
        except Exception:
            pass


def run_one(case, case_dir, app_id, app_info, persona, global_pre, turns, clean_between):
    write_payload(case, case_dir, app_info, global_pre)

    clear_logs()
    if clean_between:
        adb("shell", "am", "force-stop", app_id)
        adb("shell", "pm", "clear", app_id)
    launch_app(app_id, app_info.get("main_activity", ""))

    case_rel = rel_to_repo(case_dir)
    case_actions = case_rel + "/actions.tsv"
    env = {"ECR_ACTION_LOG": case_actions}
    if not os.environ.get("ECR_REAL_ADB"):
        env["ECR_REAL_ADB"] = shutil.which("adb") or "adb"
    for f in ("actions.tsv",):
        try:
            (case_dir / f).write_text("", encoding="utf-8")
        except OSError:
            pass
    prompt = (
        f"Read briefs/testcase.md, then execute the ONE test case in {case_rel}/case.json "
        f"until {case_rel}/verdict.json and {case_rel}/report.md are written with the Write tool. "
        f"CASE_DIR={case_rel} CASE_ID={case.get('id')} PERSONA={persona} PLATFORM=android "
        f"APP_ID={app_id} APP_NAME={app_info.get('app_name', '')}. {settings_text()} "
        f"Write only inside {case_rel}/."
    )
    out_root = case_dir.parent.parent
    out_json = out_root / "agent-output.json"
    err_file = out_root / "agent-errors.txt"
    rc = run_claude(prompt, out_json, err_file, max_turns=turns, extra_env=env,
                    timeout=max(600, turns * 25))
    shutil.copyfile(out_json, case_dir / "agent-output.json")
    shutil.copyfile(err_file, case_dir / "agent-errors.txt")
    status, details = classify_agent(case_dir / "agent-output.json", case_dir / "agent-errors.txt")
    meta = {"agent_status": status, "exit_code": rc, "finished_at": now(), **details}
    (case_dir / "agent-meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    capture_errors(case_dir, app_id)
    # build a replayable trace when possible; never breaks the run
    try:
        subprocess.run([sys.executable, str(REPO / "scripts" / "ecr_trace.py"), str(case_dir),
                        "--persona", persona, "--app-id", app_id,
                        "--agent-output", str(case_dir / "agent-output.json")],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
    except Exception:
        pass
    return status, meta


def main(argv=None):
    ap = argparse.ArgumentParser(description="Run imported test cases one by one")
    ap.add_argument("--cases-json", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--app-id", required=True)
    ap.add_argument("--persona", default="cases")
    ap.add_argument("--turns", type=int, default=60)
    ap.add_argument("--verify", default="")
    ap.add_argument("--clean-between", default="")
    ap.add_argument("--resume", action="store_true", help="skip cases that already have verdict.json")
    args = ap.parse_args(argv)

    out_dir = Path(args.out)
    cases_path = Path(args.cases_json)
    cases_data = read_json(cases_path, default=None)
    if not isinstance(cases_data, dict) or not cases_data.get("cases"):
        print(f"[用例] cases.json 无效或没有用例: {cases_path}", file=sys.stderr)
        return 1
    cases = cases_data["cases"]
    run_info = read_json(out_dir / "run_info.json", default={}) or {}
    app_info = run_info.get("app", {})
    main_serial = (run_info.get("device") or {}).get("serial", "")
    peer_serial = os.environ.get("PEER_SERIAL") or (run_info.get("peer_device") or {}).get("serial", "")
    if main_serial:
        os.environ["ANDROID_SERIAL"] = main_serial
    if peer_serial:
        os.environ["PEER_SERIAL"] = peer_serial
    global_pre = cases_data.get("global_precondition", "")
    clean_between = args.clean_between.lower() in ("1", "true", "yes", "on")

    print(f"[用例] 共 {len(cases)} 条，每条最多 {args.turns} 轮，应用 {app_info.get('app_name', '')} "
          f"({args.app_id})")
    if peer_serial:
        print(f"[用例] 对端设备: {run_info.get('peer_device', {}).get('model', '?')} ({peer_serial})，"
              f"双机用例将自动应答对端")
    else:
        print("[用例] 未检测到对端设备：需要双机的用例会自动跳过（不消耗模型轮数）")
    print(f"[用例] 全局前置条件: {global_pre or '无'}")
    aborted = None
    for idx, case in enumerate(cases, 1):
        cid = str(case.get("id", f"TC-{idx:02d}"))
        case_dir = out_dir / "cases" / safe_name(cid)
        if aborted:
            print(f"[用例] {idx}/{len(cases)} {cid}: 跳过（{aborted}）")
            continue
        if args.resume:
            done = read_json(case_dir / "verdict.json", default=None)
            if isinstance(done, dict) and str(done.get("verdict", "")).upper() in ("PASS", "FAIL", "BLOCKED"):
                print(f"[用例] {idx}/{len(cases)} {cid}: 已完成 ({done.get('verdict')})，跳过", flush=True)
                continue
            if case_dir.exists():
                shutil.rmtree(case_dir, ignore_errors=True)
        policy = normalize_policy(case.get("peer_policy"))
        needs_peer = policy in PEER_NEEDS
        if needs_peer and not peer_serial:
            write_payload(case, case_dir, app_info, global_pre)
            auto_block(case, case_dir, app_info, global_pre,
                       "需要双机（对端策略=" + policy + "），但未检测到第二台已授权设备")
            print(f"[用例] {idx}/{len(cases)} {cid}: BLOCKED (0s, 自动跳过：无对端设备)", flush=True)
            continue
        print(f"[用例] {idx}/{len(cases)} 开始 {cid} {case.get('title', '')}", flush=True)
        t0 = time.time()
        peer_proc = peer_stop = peer_err = None
        if needs_peer:
            case_dir.mkdir(parents=True, exist_ok=True)
            peer_proc, peer_stop, peer_err = start_peer(
                case_dir, peer_serial, policy, max(600, args.turns * 25) + 60)
        try:
            for attempt in (1, 2):
                status, meta = run_one(case, case_dir, args.app_id, app_info, args.persona,
                                       global_pre, args.turns, clean_between)
                verdict = read_json(case_dir / "verdict.json", default={}) or {}
                if attempt == 1 and not verdict and status in (
                        "no_output", "error", "rate_limit", "overloaded") or (
                        attempt == 1 and not verdict and meta.get("exit_code") == 124):
                    print(f"[用例] {cid}: 模型调用异常({status}, exit={meta.get('exit_code')})，重试一次", flush=True)
                    continue
                break
        finally:
            if needs_peer:
                stop_peer(peer_proc, peer_stop, peer_err)
        v = str(verdict.get("verdict", "")).upper() or status.upper()
        dur = int(time.time() - t0)
        peer_acts = 0
        if needs_peer:
            try:
                peer_acts = sum(1 for l in (case_dir / "peer.log").read_text(encoding="utf-8").splitlines()
                                if " tap " in l)
            except OSError:
                pass
        print(f"[用例] {idx}/{len(cases)} {cid}: {v} ({dur}s, agent={status}, turns={meta.get('num_turns', '?')}"
              + (f", 对端自动操作 {peer_acts} 次" if needs_peer else "") + ")", flush=True)
        if status in ABORT_STATUSES:
            aborted = f"模型调用中止: {status}"
            print(f"[用例] 检测到 {status}，停止后续用例", file=sys.stderr)

    # validate + summarize (this also runs the optional second-opinion reviewer)
    cmd = [sys.executable, str(Path(__file__).resolve().with_name("check_cases.py")),
           "--cases", str(cases_path), "--out", str(out_dir), "--app-id", args.app_id]
    if args.verify.lower() in ("1", "true", "yes", "on"):
        cmd += ["--verify", "1"]
    rc = subprocess.run(cmd).returncode
    update_run_info(out_dir, {"finished_at": now()})
    return rc


if __name__ == "__main__":
    sys.exit(main())
