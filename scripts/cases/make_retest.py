"""Build a cases.json for retesting only the cases that did not PASS last time.

Usage:
  python scripts/cases/make_retest.py <previous run dir> -o <new run dir>/cases.json

By default keeps FAIL / INVALID / ERROR / NOT_RUN / missing verdict.
Set env RETEST_INCLUDE_BLOCKED=1 to also include BLOCKED cases.
Prints the kept case ids and exits 1 if nothing to retest.
"""
import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import read_json, safe_name  # noqa: E402


def last_verdict(prev_dir, cid, findings_map):
    v = findings_map.get(cid)
    if v:
        return str(v).upper()
    raw = read_json(prev_dir / "cases" / safe_name(cid) / "verdict.json", default=None)
    if isinstance(raw, dict) and raw.get("verdict"):
        return str(raw.get("verdict")).upper()
    return ""


def main(argv=None):
    ap = argparse.ArgumentParser(description="Filter previous non-PASS cases for retest")
    ap.add_argument("prev_dir")
    ap.add_argument("-o", "--out", required=True)
    args = ap.parse_args(argv)
    prev_dir = Path(args.prev_dir)
    src = read_json(prev_dir / "cases.json", default=None)
    if not isinstance(src, dict) or not src.get("cases"):
        print(f"[重测] 找不到有效的上次用例记录: {prev_dir / 'cases.json'}", file=sys.stderr)
        return 1
    findings = read_json(prev_dir / "findings.json", default={}) or {}
    findings_map = {str(c.get("id")): c.get("verdict") for c in findings.get("cases", []) if isinstance(c, dict)}
    include_blocked = os.environ.get("RETEST_INCLUDE_BLOCKED", "").strip().lower() in ("1", "true", "yes", "on")
    kept, skipped, skipped_blocked = [], 0, 0
    for case in src["cases"]:
        cid = str(case.get("id", ""))
        v = last_verdict(prev_dir, cid, findings_map)
        if v == "PASS":
            skipped += 1
        elif v == "BLOCKED" and not include_blocked:
            skipped_blocked += 1
        else:
            kept.append(case)
    if not kept:
        print(f"[重测] 上次运行没有需要重测的用例: {prev_dir}"
              + (f"（另有 {skipped_blocked} 条 BLOCKED，set RETEST_INCLUDE_BLOCKED=1 可包含）" if skipped_blocked else ""),
              file=sys.stderr)
        return 1
    out = dict(src)
    out["cases"] = kept
    out["retest_of"] = str(prev_dir.resolve())
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[重测] 从 {prev_dir} 选出 {len(kept)} 条失败用例（跳过 {skipped} 条 PASS"
          + (f"、{skipped_blocked} 条 BLOCKED" if skipped_blocked else "") + "）: "
          + ", ".join(str(c.get("id")) for c in kept[:30]) + (" ..." if len(kept) > 30 else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
