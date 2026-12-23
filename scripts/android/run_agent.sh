#!/usr/bin/env bash
# Runs inside android-emulator-runner once the emulator is up: checks that
# blocked hosts are unreachable, applies the persona's phone settings,
# installs the app and hands the emulator to Claude Code. The agent's output
# goes to results/ (encrypted later), never to the public log.
set -uo pipefail
cd "$(dirname "$0")/../.." 2>/dev/null || true
mkdir -p "results/$PERSONA" 2>/dev/null || true
# Device selection from run_info.json (written by run_prepare): ANDROID_SERIAL makes
# every adb call below / inside the agent target the main phone, even if a second
# phone (peer) is connected to the PC for dual-device cases.
MAIN_SERIAL=$(python3 -c 'import json,sys; print((json.load(open(sys.argv[1], encoding="utf-8")).get("device") or {}).get("serial", ""))' "results/$PERSONA/run_info.json" 2>/dev/null || true)
PEER_SERIAL=$(python3 -c 'import json,sys; print((json.load(open(sys.argv[1], encoding="utf-8")).get("peer_device") or {}).get("serial", ""))' "results/$PERSONA/run_info.json" 2>/dev/null || true)
[ -n "$MAIN_SERIAL" ] && export ANDROID_SERIAL="$MAIN_SERIAL"
[ -n "$PEER_SERIAL" ] && export PEER_SERIAL="$PEER_SERIAL"
adb wait-for-device
# Isolated Claude config for the test agent: no operator memory/skills/hooks mixed in
if [ -n "${LLM_BASE_URL:-}" ]; then
  export CLAUDE_CONFIG_DIR="$PWD/results/$PERSONA/.claude-config"
  mkdir -p "$CLAUDE_CONFIG_DIR" 2>/dev/null || true
fi
# 1. Blocked hosts must not resolve to a real IP from inside the emulator
for h in ${BLOCK_HOSTS:-}; do
  ip=$(adb shell ping -c 1 -W 2 "$h" 2>&1 | head -1 | grep -oE '\(([0-9]{1,3}\.){3}[0-9]{1,3}\)' | tr -d '()')
  case "$ip" in ""|0.0.0.0|127.*) ;; *) echo "$h reachable from the emulator ($ip): aborting"; exit 1 ;; esac
done
# 2. Phone language (the emulator boots in en-US; google_apis images allow adb root)
if [ "$(adb shell getprop persist.sys.locale | tr -d '\r')" != "$LOCALE" ]; then
  adb root >/dev/null 2>&1; sleep 3; adb wait-for-device
  adb shell "setprop persist.sys.locale $LOCALE; setprop ctl.restart zygote"; sleep 10; adb wait-for-device
  for i in $(seq 1 60); do [ "$(adb shell getprop sys.boot_completed | tr -d '\r')" = 1 ] && break; sleep 3; done
fi
# 3. App + persona settings. The package inside the APK wins over app_id
# (which may be the iOS bundle id)
AAPT2=$(ls "${ANDROID_HOME:-/usr/local/lib/android/sdk}"/build-tools/*/aapt2 2>/dev/null | sort -V | tail -1)
PKG=$([ -n "$AAPT2" ] && "$AAPT2" dump packagename app.apk 2>/dev/null | tr -d '\r')
if [ -n "$PKG" ] && [ "$PKG" != "$APP_ID" ]; then echo "Package read from the APK (differs from app_id)"; APP_ID=$PKG; fi
export APP_ID
# The package string comes from the APK (an attacker-controlled artifact) and is passed to
# `adb shell`, which joins its arguments into one command the device shell parses: a package
# named `x; id` would run `id` on the emulator, as root when `adb root` ran above.
# scripts/device_state.py already refuses such a value; the same rule applies here.
case "$APP_ID" in ""|*[!A-Za-z0-9._-]*) echo "::error::invalid app id from the APK or app_id: refusing to pass it to adb"; exit 1 ;; esac
if [ "${NO_GRANT:-false}" = true ]; then
  adb install -r app.apk || echo "install failed: app.apk"   # no -g: runtime permission dialogs stay visible
else
  adb install -r -g app.apk || adb install -r app.apk
fi
if [ "${CLEAR_DATA:-false}" = true ]; then
  adb shell pm clear "$APP_ID" >/dev/null 2>&1 || true
  echo "App data cleared (first-launch test)"
fi
adb shell settings put system font_scale "${FONT_SCALE:-1.0}"
if [ "${THEME:-light}" = dark ]; then
  adb shell cmd uimode night yes
else
  adb shell cmd uimode night no >/dev/null 2>&1 || true
fi
# High contrast text and color blindness filter. Animations are already off on every emulator (disable-animations in the workflow).
# Color blindness simulation is applied directly to screenshots in scripts/android/screen.py, since SurfaceFlinger's
# display daltonizer does not affect `adb exec-out screencap`.
A11Y=""
if [ "${INCREASE_CONTRAST:-false}" = true ]; then
  adb shell settings put secure high_text_contrast_enabled 1 && A11Y="$A11Y, high contrast text on"
fi
if [ -n "${COLOR_FILTER:-}" ]; then
  export COLOR_FILTER
  A11Y="$A11Y, color filter $COLOR_FILTER (your screenshots show the colors as a person with $COLOR_FILTER sees them: report what can only be told apart by color, not the changed colors themselves)"
fi
if [ -n "${NETWORK:-}" ]; then
  case "$NETWORK" in
    slow)  NET_SPEED="edge"; NET_DELAY="edge" ;;
    flaky) NET_SPEED="edge"; NET_DELAY="500:3000" ;;   # same speed as slow, replies come 0.5 to 3 s late: gsm speed (14.4 kbit/s) left the app as good as offline
    *)     NET_SPEED="";     NET_DELAY="" ;;
  esac
  if [ -n "$NET_SPEED" ]; then
    if adb emu network speed "$NET_SPEED" >/dev/null 2>&1 && adb emu network delay "$NET_DELAY" >/dev/null 2>&1; then
      A11Y="$A11Y, $NETWORK network (the phone is on a $NETWORK connection: report spinners that never stop, double submits or errors with no message, not normal loading time)"
      echo "Network $NETWORK, as the emulator reports it:"
      adb emu network status 2>/dev/null | grep -E 'speed|latency' || true
    else
      adb emu network speed full >/dev/null 2>&1 || true
      adb emu network delay none >/dev/null 2>&1 || true
      echo "Could not set $NETWORK network: persona runs without it"
    fi
  fi
fi
adb emu geo fix "${GEO#*,}" "${GEO%,*}" >/dev/null 2>&1   # longitude first
# Keep the phone awake and unlocked during unattended runs (a sleeping screen drops
# input events and screencap/UI dumps no longer change)
adb shell svc power stayon true >/dev/null 2>&1 || true
adb shell settings put system screen_off_timeout 1800000 >/dev/null 2>&1 || true
adb shell input keyevent KEYCODE_WAKEUP >/dev/null 2>&1 || true
adb shell wm dismiss-keyguard >/dev/null 2>&1 || true
# Some apps (XLink) ship their launcher alias disabled by default, so monkey finds no
# launcher activity on a fresh install: fall back to the first activity in the manifest.
MAIN_ACT=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1], encoding="utf-8")).get("app", {}).get("main_activity", ""))' "results/$PERSONA/run_info.json" 2>/dev/null || true)
if [ -n "$MAIN_ACT" ]; then
  echo "Launching $APP_ID/$MAIN_ACT"
  adb shell am start -n "$APP_ID/$MAIN_ACT" >/dev/null 2>&1 || true
else
  adb shell monkey -p "$APP_ID" -c android.intent.category.LAUNCHER 1 >/dev/null 2>&1 || true
fi
adb logcat -c; sleep 5
# 4. Optional screen recording, kept in results/ (encrypted like the rest)
REC=""
if [ "${RECORD_VIDEO:-false}" = true ]; then
  adb shell settings put system show_touches 1
  SZ=$(adb shell wm size | grep -oE '[0-9]+x[0-9]+' | tail -1); W=${SZ%x*}; H=${SZ#*x}
  RW=$((W * 2 / 3 / 16 * 16)); RH=$((H * RW / W / 16 * 16))   # 2/3 size, multiples of 16 for the encoder
  rm -f /tmp/stop-rec
  # screenrecord stops at 180 s: chain files until the agent is done
  ( i=0; opt="--size ${RW}x${RH}"
    while [ ! -f /tmp/stop-rec ] && [ $i -lt 40 ]; do
      i=$((i + 1)); t0=$(date +%s)
      adb shell screenrecord $opt --bit-rate 4000000 --time-limit 180 "/data/local/tmp/rec_$(printf %02d $i).mp4"   # out of the shared storage: the app's gallery would show it
      [ $(($(date +%s) - t0)) -lt 3 ] && opt=""   # size refused: native size
    done ) &
  REC=$!
fi
# 5. The agent: only the listed tools, nothing else (another model API if llm_base_url is set).
# Its adb goes through scripts/android/shim/adb, which notes each tap and runs the real adb:
# scripts/ecr_trace.py turns these notes into a path that replays with no model.
# With map=robot or robot+agent, a robot with no model maps the screens first (scripts/android/crawl.py);
# with robot+agent, an agent is called only when the robot met a form it could not pass.
ECR_REAL_ADB="$(command -v adb)"
export ECR_REAL_ADB
# The app under test writes the text this agent reads, so a tool grant is a trust boundary.
# Read is the files the briefs name (not the workspace: .git/config holds a token), writes stay
# in results/. No `cat`: Read covers the same files.
SETTINGS="Device: ${DEVICE}, font scale x${FONT_SCALE:-1.0}, theme ${THEME:-light}${A11Y}, language $LOCALE."
CODE=0
MODE="${MODE:-}"
if [ "$MODE" = cases ]; then
  # Imported test cases: scripts/cases/run_cases.py runs one agent session per case
  source scripts/llm_env.sh || exit 1
  ARGS="--cases-json results/$PERSONA/cases.json --out results/$PERSONA --app-id $APP_ID --persona $PERSONA --turns ${CASE_TURNS:-60}"
  case "${VERIFY:-}" in ""|0|false|no) ;; *) ARGS="$ARGS --verify 1" ;; esac
  case "${CLEAN_BETWEEN:-}" in ""|0|false|no) ;; *) ARGS="$ARGS --clean-between 1" ;; esac
  python3 scripts/cases/run_cases.py $ARGS
  CODE=$?
elif [ "$MODE" = new ]; then
  # New-user blind exploration: no app-specific goal, generic briefs/newuser.md
  source scripts/llm_env.sh || exit 1
  APP_NAME=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1], encoding="utf-8")).get("app", {}).get("app_name", ""))' "results/$PERSONA/run_info.json" 2>/dev/null || true)
  ECR_ACTION_LOG="$PWD/results/$PERSONA/actions.tsv"; export ECR_ACTION_LOG; : > "$ECR_ACTION_LOG"
  PATH="$PWD/scripts/android/shim:$PATH" claude -p "Read ${NEWUSER_BRIEF:-briefs/newuser.md} first, then do the mission until the final report. PERSONA=$PERSONA PLATFORM=android APP_ID=$APP_ID APP_NAME=${APP_NAME:-unknown}. $SETTINGS Report anything that does not fit this screen (cut text, off-screen buttons, broken layout)." \
    --model "${MODEL:-sonnet}" --max-turns "${MAX_TURNS:-150}" --output-format json --permission-mode bypassPermissions \
    > results/agent-output.json 2> results/agent-errors.txt
  CODE=$?
  python3 scripts/agent_status.py results/agent-output.json results/agent-errors.txt "$PERSONA" || true
  python3 scripts/ecr_trace.py "results/$PERSONA" --persona "$PERSONA" --app-id "$APP_ID" --agent-output results/agent-output.json || true
  { echo "=== crash ==="; adb logcat -b crash -d 2>/dev/null | grep -v '^---' || true
    echo "=== events ==="; adb logcat -b events -d 2>/dev/null | grep -E 'am_anr|am_crash' || true; } > "results/$PERSONA/device-errors.txt"
  python3 scripts/cases/check_newuser.py --out "results/$PERSONA" --app-id "$APP_ID"
  CODE=$?
else
  echo "Unknown MODE='${MODE}' (only cases / new are supported)" >&2
  CODE=2
fi
if [ -n "$REC" ]; then
  touch /tmp/stop-rec; adb shell pkill -INT screenrecord; sleep 4; kill "$REC" 2>/dev/null
  mkdir -p "results/$PERSONA/video"
  for f in $(adb shell ls /data/local/tmp/ | tr -d '\r' | grep '^rec_'); do adb pull "/data/local/tmp/$f" "results/$PERSONA/video/" >/dev/null 2>&1; done
fi
echo "Agent finished (exit $CODE), $(find "results/$PERSONA" -type f | wc -l) files"
