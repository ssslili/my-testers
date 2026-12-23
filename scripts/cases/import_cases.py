"""Import test cases from .xlsx, .csv/.tsv or .md into a normalized cases.json.

Usage:
  python scripts/cases/import_cases.py <cases file> -o results/<run>/cases.json

Supported columns (Chinese or English aliases):
  用例编号 / id            case id (auto TC-01.. when empty)
  模块 / module            optional module name
  用例名称 / title         optional short title
  前置条件 / precondition  optional, per case
  步骤 / steps             required, newline or 1) 2) 3) numbered
  预期结果 / expected      required
  优先级 / priority        optional
  预期包含文字 / expect_text optional, comma/newline separated UI text that must be visible for PASS

Markdown files support either a pipe table with a header row, or blocks:
  ## TC-01 用例名称
  - 前置条件: ...
  - 步骤: 1) ... 2) ...
  - 预期结果: ...
A line "全局前置条件: ..." (optionally after '#' or '>') applies to every case.

Exit codes: 0 imported, 1 error (message says which row/case is wrong).
"""
import argparse
import csv
import hashlib
import io
import json
import re
import sys
import time
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

ALIASES = {
    "id": ["用例编号", "编号", "用例id", "用例ID", "id", "caseid", "case_id", "case id", "no"],
    "title": ["用例名称", "名称", "标题", "title", "name"],
    "module": ["模块", "功能模块", "所属模块", "module"],
    "precondition": ["前置条件", "前提条件", "precondition", "preconditions", "pre-condition"],
    "steps": ["步骤", "操作步骤", "测试步骤", "steps", "step", "test steps"],
    "expected": ["预期结果", "预期", "expected", "expected result", "expectedresult"],
    "priority": ["优先级", "级别", "priority"],
    "expect_text": ["预期包含文字", "预期文本", "检查文字", "期望文字", "expect text", "expecttext", "check text", "check_text"],
    "peer_policy": ["对端策略", "对端操作", "对端动作", "peer", "peer policy", "peer_policy", "peer action"],
}
GLOBAL_KEYS = ["全局前置条件", "全局前置", "global precondition", "precondition (global)"]
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def norm(s):
    return re.sub(r"[\s_\-.]+", "", str(s or "").strip().lower()).replace("：", "")


ALIAS_MAP = {}
for field, names in ALIASES.items():
    for n in names:
        ALIAS_MAP[norm(n)] = field


def split_steps(s):
    s = str(s or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not s:
        return []
    lines = [x.strip() for x in s.split("\n") if x.strip()]
    if len(lines) > 1:
        return lines
    line = lines[0]
    markers = list(re.finditer(r"(?:^|\s)(\d+[).、:：]|[①②③④⑤⑥⑦⑧⑨⑩])\s*", line))
    if len(markers) >= 2:
        out = []
        for i, m in enumerate(markers):
            end = markers[i + 1].start() if i + 1 < len(markers) else len(line)
            part = line[m.end():end].strip()
            if part:
                out.append(part)
        if out:
            return out
    return [line]


def normalize_peer(v):
    v = str(v or "").strip().lower()
    return {
        "接受": "accept", "accept_chat": "accept", "accept chat": "accept", "接受请求": "accept",
        "接听": "accept_calls", "answer": "accept_calls", "接受并接听": "accept_calls",
        "拒绝": "reject", "decline": "reject",
        "忽略": "ignore", "不操作": "ignore", "无": "ignore", "none": "ignore", "": "",
    }.get(v, v)


def split_texts(s):
    s = str(s or "").strip()
    if not s:
        return []
    parts = re.split(r"[\n,，;；、]+", s)
    return [p.strip() for p in parts if p.strip()]


def column_map(header_row):
    mapping = {}
    for idx, cell in enumerate(header_row):
        field = ALIAS_MAP.get(norm(cell))
        if field and field not in mapping:
            mapping[field] = idx
    return mapping


def rows_to_cases(rows, source, global_pre):
    errors = []
    mapping = {}
    start = 0
    # find the header row among the first 10 rows
    for i, row in enumerate(rows[:10]):
        m = column_map(row)
        if "steps" in m and "expected" in m:
            mapping = m
            start = i + 1
            break
    if not mapping:
        raise ValueError("找不到表头行（至少需要包含: 步骤/操作步骤 和 预期结果/expected 两列）")
    cases = []
    seen = set()
    for ridx in range(start, len(rows)):
        row = [("" if c is None else str(c).strip()) for c in rows[ridx]]
        if not any(row):
            continue
        def get(field):
            idx = mapping.get(field)
            if idx is None or idx >= len(row):
                return ""
            return row[idx].strip()
        row_no = ridx + 1
        # continue collecting global precondition rows above the header? not needed
        cid = get("id") or f"TC-{len(cases) + 1:02d}"
        steps = split_steps(get("steps"))
        expected = get("expected")
        if not steps:
            errors.append(f"第 {row_no} 行 ({cid}): 步骤为空")
        if not expected:
            errors.append(f"第 {row_no} 行 ({cid}): 预期结果为空")
        if cid in seen:
            errors.append(f"第 {row_no} 行 ({cid}): 用例编号重复")
        seen.add(cid)
        cases.append({
            "id": cid,
            "title": get("title"),
            "module": get("module"),
            "precondition": get("precondition"),
            "steps": steps,
            "expected": expected,
            "priority": get("priority"),
            "expect_text": split_texts(get("expect_text")),
            "peer_policy": normalize_peer(get("peer_policy")),
        })
    if errors:
        raise ValueError("\n".join(errors))
    if not cases:
        raise ValueError("没有读到任何用例数据行")
    return cases


def read_xlsx(path):
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        shared = []
        if "xl/sharedStrings.xml" in names:
            root = ET.fromstring(z.read("xl/sharedStrings.xml"))
            for si in root.findall(f"{NS}si"):
                shared.append("".join(t.text or "" for t in si.iter(f"{NS}t")))
        sheets = sorted(n for n in names if re.match(r"xl/worksheets/sheet\d+\.xml$", n))
        if not sheets:
            raise ValueError("xlsx 中没有工作表")
        root = ET.fromstring(z.read(sheets[0]))
        rows = []
        for row in root.iter(f"{NS}row"):
            cells = {}
            auto_col = 0
            for c in row.findall(f"{NS}c"):
                ref = c.get("r") or ""
                m = re.match(r"([A-Z]+)", ref)
                if m:
                    col = 0
                    for ch in m.group(1):
                        col = col * 26 + (ord(ch) - 64)
                    col -= 1
                else:
                    col = auto_col
                auto_col = col + 1
                t = c.get("t")
                if t == "inlineStr":
                    is_el = c.find(f"{NS}is")
                    val = "".join(x.text or "" for x in is_el.iter(f"{NS}t")) if is_el is not None else ""
                else:
                    v = c.find(f"{NS}v")
                    val = v.text if v is not None and v.text is not None else ""
                    if t == "s" and val:
                        try:
                            val = shared[int(val)]
                        except (ValueError, IndexError):
                            pass
                cells[col] = val
            if cells:
                width = max(cells) + 1
                rows.append([cells.get(i, "") for i in range(width)])
        return rows


def read_csv(path):
    raw = Path(path).read_bytes()
    text = None
    for enc in ("utf-8-sig", "gb18030", "utf-16"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        text = raw.decode("utf-8", "replace")
    delim = "\t" if path.suffix.lower() == ".tsv" else ","
    first = text.splitlines()[0] if text.splitlines() else ""
    if delim == "," and first.count("\t") > first.count(","):
        delim = "\t"
    return [row for row in csv.reader(io.StringIO(text), delimiter=delim)]


def markdown_table(lines):
    block = []
    for line in lines:
        if line.strip().startswith("|"):
            block.append(line.strip())
        elif block:
            break
    if len(block) < 3:
        return None
    def cells(line):
        return [c.strip() for c in line.strip().strip("|").split("|")]
    header = cells(block[0])
    if not all(re.fullmatch(r":?-{2,}:?", c.replace(" ", "")) for c in cells(block[1])):
        return None
    return [header] + [cells(x) for x in block[2:]]


def read_md(path):
    lines = Path(path).read_text(encoding="utf-8-sig", errors="replace").splitlines()
    global_pre = ""
    for i, line in enumerate(lines):
        plain = line.strip().lstrip("#>-* ").strip()
        for key in GLOBAL_KEYS:
            m = re.match(rf"^{re.escape(key)}\s*[:：]\s*(.+)$", plain, re.I)
            if m:
                global_pre = m.group(1).strip()
                lines[i] = ""
                break
        if global_pre:
            break
    # 1) pipe table
    table = markdown_table(lines)
    if table:
        return rows_to_cases(table, "table", global_pre), global_pre
    # 2) blocks starting with "## TC-01 ..."
    cases = []
    errors = []
    cur = None
    last_key = None

    def new_case(cid, title):
        return {"id": cid, "title": title, "module": "", "precondition": "", "steps": [],
                "expected": "", "priority": "", "expect_text": [], "peer_policy": ""}

    for line in lines:
        raw = line.rstrip()
        m = re.match(r"^\s*#{1,4}\s*([A-Za-z]+[-_]?\d+|\d+)\s*(.*)$", raw)
        if m:
            if cur:
                cases.append(cur)
            cur = new_case(m.group(1).strip(), m.group(2).strip())
            last_key = None
            continue
        if cur is None:
            continue
        body = re.sub(r"^\s*[-*]\s*", "", raw).strip()
        if not body:
            continue
        km = re.match(r"^([^:：]+)[:：]\s*(.*)$", body)
        field = ALIAS_MAP.get(norm(km.group(1))) if km else None
        if field:
            value = km.group(2).strip()
            last_key = field
            if field == "steps":
                cur["steps"] = split_steps(value)
            elif field == "expect_text":
                cur["expect_text"] = split_texts(value)
            elif field == "peer_policy":
                cur["peer_policy"] = normalize_peer(value)
            else:
                cur[field] = value
        elif last_key == "steps":
            cur["steps"].append(body)
        elif last_key == "expected":
            cur["expected"] = (cur["expected"] + " " + body).strip()
    if cur:
        cases.append(cur)
    if not cases:
        raise ValueError("Markdown 中既没有用例表格，也没有 '## TC-01 标题' 形式的用例块")
    seen = set()
    for i, c in enumerate(cases):
        if not c["id"]:
            c["id"] = f"TC-{i + 1:02d}"
        if not c["steps"]:
            errors.append(f"{c['id']}: 步骤为空")
        if not c["expected"]:
            errors.append(f"{c['id']}: 预期结果为空")
        if c["id"] in seen:
            errors.append(f"{c['id']}: 用例编号重复")
        seen.add(c["id"])
    if errors:
        raise ValueError("\n".join(errors))
    return cases, global_pre


def load_cases(path):
    p = Path(path)
    ext = p.suffix.lower()
    global_pre = ""
    if ext == ".xlsx":
        cases = rows_to_cases(read_xlsx(p), "xlsx", "")
    elif ext in (".csv", ".tsv"):
        rows = read_csv(p)
        cases = rows_to_cases(rows, "csv", "")
    elif ext in (".md", ".markdown", ".txt"):
        cases, global_pre = read_md(p)
    else:
        raise ValueError(f"不支持的用例文件格式: {ext}（支持 .xlsx / .csv / .tsv / .md）")
    return cases, global_pre


def main(argv=None):
    ap = argparse.ArgumentParser(description="Import test cases into cases.json")
    ap.add_argument("source", help="testcase file (.xlsx/.csv/.tsv/.md)")
    ap.add_argument("-o", "--out", required=True, help="output cases.json")
    args = ap.parse_args(argv)
    src = Path(args.source)
    if not src.is_file():
        print(f"[导入] 找不到用例文件: {src}", file=sys.stderr)
        return 1
    try:
        cases, global_pre = load_cases(src)
    except Exception as e:
        print(f"[导入] 用例文件有错误:\n{e}", file=sys.stderr)
        return 1
    data = {
        "source": str(src.resolve()),
        "source_sha256": hashlib.sha256(src.read_bytes()).hexdigest(),
        "imported_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "global_precondition": global_pre,
        "cases": cases,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[导入] 共 {len(cases)} 条用例: {', '.join(c['id'] for c in cases[:20])}"
          + (" ..." if len(cases) > 20 else ""))
    for c in cases:
        print(f"  - {c['id']} {c.get('title', '')} 步骤数={len(c['steps'])} 预期={c['expected'][:40]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
