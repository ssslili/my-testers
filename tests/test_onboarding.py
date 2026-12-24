import json
from pathlib import Path
import struct
import subprocess as sp
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zlib

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts/cases"
sys.path.insert(0, str(SCRIPTS))
from device import locked, select_device, check_png, point
from verify_run import verify, read


def sample():
    def chunk(kind, data):
        return struct.pack(">I",len(data)) + kind + data + struct.pack(">I",zlib.crc32(kind+data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR",struct.pack(">IIBBBBB",1,1,8,2,0,0,0))
            + chunk(b"IDAT",zlib.compress(bytes(4))) + chunk(b"IEND",b""))


class Checks(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.cases = self.root/"cases.json"

    def call(self, script, *args):
        return sp.run([sys.executable, SCRIPTS/script, *args], capture_output=True, cwd=ROOT).returncode

    def load_cases(self, name):
        self.assertEqual(self.call("import_cases.py",ROOT/"testcases"/name,"-o",self.cases),0)
        return read(self.cases)["cases"]

    def test_keyguard(self):
        self.assertTrue(locked("", "KeyguardServiceDelegate\n  showing=true\n  inputRestricted=true", ""))
        self.assertTrue(locked("mWakefulness=Asleep", "", ""))
        self.assertFalse(locked("", "KeyguardServiceDelegate\n  showing=false\n  inputRestricted=false", ""))

    def test_device_selection(self):
        self.assertEqual(select_device("List of devices attached\nA device"),"A")
        self.assertEqual(select_device("A device\nB device","B"),"B")
        for output in ("", "A unauthorized", "A offline", "A device\nB device"):
            with self.assertRaises(ValueError):
                select_device(output)

    def test_ambiguous_click(self):
        n = '<node text="OK" bounds="[1,2][21,22]"/>'
        self.assertEqual(point(ET.fromstring(n),"tap-text","OK"),(11,12))
        with self.assertRaises(ValueError):
            point(ET.fromstring("<root>"+n+n+"</root>"),"tap-text","OK")

    def test_png(self):
        self.assertEqual(check_png(sample()), (1,1))
        for b in (b"",sample()[:-5],sample()[:30]+b"xxx"+sample()[33:]):
            with self.assertRaises(ValueError):
                check_png(b)

    def test_csv_and_md(self):
        self.assertEqual(len(self.load_cases("示例-模板.csv")),4)
        self.assertEqual(len(self.load_cases("recorder_gpt.md")),5)

    def test_invalid_cases(self):
        f = self.root/"bad.csv"
        for rows in ("TC-01,,visible", "TC-01,tap,", "TC-01,tap,visible\nTC-01,tap,visible"):
            f.write_text("用例编号,步骤,预期结果\n"+rows,encoding="utf8")
            self.assertNotEqual(self.call("import_cases.py",f,"-o",self.cases),0)

    def summarize(self):
        return self.call("check_cases.py","--cases",self.cases,"--out",self.root,"--verify","0")

    def test_not_run_missing_evidence_retest(self):
        self.load_cases("recorder_gpt.md")
        for i, verdict in enumerate(["PASS","PASS","BLOCKED"],1):
            cid = f"TC-{i:02d}"
            d = self.root/"cases"/cid
            d.mkdir(parents=True)
            if i==1:
                (d/"01.png").write_bytes(sample())
            (d/"verdict.json").write_text(json.dumps(dict(id=cid,actual="test",verdict=verdict,
                blocked_at="prerequisite",screens=[] if i==3 else ["01.png"])))
        self.assertEqual(self.summarize(),2)
        self.assertEqual([r["verdict"] for r in read(self.root/"findings.json")["cases"]],
                         ["PASS","INVALID","BLOCKED","NOT_RUN","NOT_RUN"])
        out = self.root/"retest.json"
        self.assertEqual(self.call("make_retest.py",self.root,"-o",out),0)
        self.assertEqual([r["id"] for r in read(out)["cases"]],["TC-02","TC-04","TC-05"])

    def test_integrity(self):
        cases = self.load_cases("recorder_gpt.md")
        (self.root/"run_info.json").write_text(json.dumps(dict(device=dict(serial="mock"),app={})))
        lines = []
        for c, count in zip(cases,[1,2,3,2,2]):
            cid = c["id"]
            d = self.root/"cases"/cid
            d.mkdir(parents=True)
            names = [f"{j+1:02d}.png" for j in range(count)]
            for n in names:
                (d/n).write_bytes(sample())
                lines.append(f"[image](cases/{cid}/{n})")
            lines.append(f"**{cid}** test")
            (d/"verdict.json").write_text(json.dumps(dict(id=cid,verdict="PASS",actual="test",screens=names)))
        self.assertEqual(self.summarize(),0)
        with (self.root/"summary.md").open("a",encoding="utf8") as f:
            f.write("\n".join(lines))
        self.assertEqual(verify(self.root,True),0)
        (d/"01.png").write_bytes(b"corrupt")
        with self.assertRaises(ValueError):
            verify(self.root,True)
