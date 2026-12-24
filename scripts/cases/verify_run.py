"""Offline integrity checks. No model or device required."""
from collections import Counter
import json
from pathlib import Path
import sys
from common import safe_name
from device import check_png
from levels import validate, coverage


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def verify(root, recorder=False):
    info = read(root / "run_info.json")
    batch = read(root / "cases.json")
    validate(batch, info)
    ids = [str(c["id"]) for c in batch["cases"]]
    result = read(root / "findings.json")
    summary = (root / "summary.md").read_text(encoding="utf8")
    if "strategy" in batch:
        meta = batch["strategy"]
        if read(root/"coverage.json") != coverage(batch, result) or f"## {meta['level']} {meta['title']}" not in summary:
            raise ValueError("Missing or stale level report")
    rows = result["cases"]
    if not ids or len(set(ids)) != len(ids) or ids != [r["id"] for r in rows]:
        raise ValueError("Case list mismatch")
    if recorder and ids != [f"TC-{n:02d}" for n in range(1, 6)]:
        raise ValueError("Expected five recorder cases")
    if not info["device"]["serial"] or result["run"]["app"] != info["app"] or result["run"]["device"] != info["device"]:
        raise ValueError("Missing or inconsistent run metadata")
    counts = Counter(r["verdict"] for r in rows)
    if counts != Counter({k:v for k,v in result["counts"].items() if v}):
        raise ValueError("Count mismatch")
    total = 0
    for i, row in enumerate(rows):
        cid = row["id"]
        folder = root / "cases" / safe_name(cid)
        if row["verdict"] not in ("PASS", "FAIL", "BLOCKED"):
            raise ValueError(f"{cid}: incomplete or invalid result ({row['verdict']})")
        raw = read(folder / "verdict.json")
        if raw["id"] != cid or raw["verdict"] != row["agent_verdict"] or not raw["actual"].strip():
            raise ValueError(f"{cid}: missing or inconsistent observation")
        if " ".join(raw["actual"].split()) != row["actual"]:
            raise ValueError(f"{cid}: stale report, rerun report")
        if f"**{cid}** {raw['actual']}" not in summary:
            raise ValueError(f"{cid}: missing summary detail")
        names = raw["screens"]
        if set(names) != {n+".png" for n in row["screens"]}:
            raise ValueError(f"{cid}: screenshot list changed")
        minimum = 0 if row["verdict"] == "BLOCKED" else 1
        if row["verdict"] == "PASS":
            minimum = batch.get("strategy", {}).get("min_screens", {}).get(cid, 1)
        if recorder and row["verdict"] == "PASS":
            minimum = [1, 2, 3, 2, 2][i]
        if len(set(names)) < minimum:
            raise ValueError(f"{cid}: need at least {minimum} screenshots")
        for name in names:
            if Path(name).name != name or not Path(name).stem.isdigit():
                raise ValueError("Invalid screenshot path")
            img = folder / name
            check_png(img.read_bytes())
            if "(" + img.relative_to(root).as_posix() + ")" not in summary:
                raise ValueError(f"{cid}: missing screenshot link")
            total += 1
    status = "BLOCKED" if counts["BLOCKED"] else "COMPLETE"
    print(json.dumps(dict(status=status, counts=dict(counts), screenshots=total)))
    return 2 if counts["BLOCKED"] else 0


if __name__ == "__main__":
    try:
        sys.exit(verify(Path(sys.argv[1]), "--recorder" in sys.argv))
    except (ValueError, KeyError, OSError, TypeError, IndexError) as exc:
        sys.exit(f"INVALID: {exc}")
