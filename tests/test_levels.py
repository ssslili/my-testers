from pathlib import Path
import subprocess as sp
import sys
from tempfile import TemporaryDirectory
import unittest
import os

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/cases"))
from levels import RECORDER, explore, plan, read, select, validate, write
from import_cases import load_cases
from test_onboarding import sample


class Levels(unittest.TestCase):
    def setUp(self):
        old = os.getcwd()
        self.addCleanup(os.chdir, old)
        os.chdir(ROOT)
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_cumulative(self):
        ids = []
        for level, size in (("L0",1),("L1",5),("L2",9),("L3",15)):
            _, b = plan([level, RECORDER])
            self.assertEqual(len(b["cases"]),size)
            self.assertEqual(b["strategy"]["ids"][:len(ids)],ids)
            ids = b["strategy"]["ids"]

    def test_osclock(self):
        for level, size in (("L1",4),("L2",6),("L3",9)):
            _, batch = plan([level,"com.android.deskclock"])
            self.assertEqual(len(batch["cases"]),size)
            self.assertEqual(batch["strategy"]["min_screens"]["TC-05"],4)
        with self.assertRaises(ValueError):
            plan(["L1","com.google.android.deskclock"])

    def test_wrong_target_and_missing_labels(self):
        with self.assertRaises(ValueError):
            plan(["L1","org.example.notes"])
        with self.assertRaises(ValueError):
            plan(["L2",RECORDER,"--cases","testcases/recorder_gpt.md"])
        with self.assertRaises(ValueError):
            plan(["L0",RECORDER,"--budget","1"])
        cases = plan(["L3",RECORDER])[1]["cases"]
        for tag in ("异常","边界","兼容性","L2"):
            with self.assertRaises(ValueError):
                select([c for c in cases if tag not in c["module"]],"L3")

    def test_other_package_csv(self):
        csv = self.root/"notes.csv"
        csv.write_text("用例编号,模块,用例名称,步骤,预期结果\nN-1,L1/功能/首页,首页,打开,标题可见",encoding="utf8")
        _, b = plan(["L1","org.example.notes","--cases",str(csv)])
        self.assertEqual(b["strategy"]["ids"],["N-1"])

    def test_exploration_guardrails(self):
        for number in ("0","151"):
            with self.assertRaises(ValueError):
                plan(["L4",RECORDER,"--budget",number])
        b = plan(["L4",RECORDER,"--budget","1"])[1]
        write(self.root/"cases.json",b)
        args = ["搜索","清空","点击清空","文字消失"]
        with self.assertRaises(ValueError):
            explore(self.root,"finish",["done","none"])
        explore(self.root,"discover",args)
        with self.assertRaises(ValueError):
            explore(self.root,"finish",["done","none"])
        d = self.root/"cases/EX-001"
        d.mkdir(parents=True)
        write(d/"verdict.json",{})
        with self.assertRaises(ValueError):
            explore(self.root,"discover",["播放",*args[1:]])
        explore(self.root,"finish",["done","none"])
        with self.assertRaises(ValueError):
            explore(self.root,"discover",args)

    def test_real_cli_reports_without_device(self):
        # Isolate generated fixture batches using a temporary copy of the CLI.
        import shutil
        base = self.root
        shutil.copytree(ROOT/"scripts/cases",base/"scripts/cases",ignore=shutil.ignore_patterns("__pycache__"))
        def run(op, name, *args, expected=0):
            proc = sp.run([sys.executable,base/"scripts/cases/gpt.py",op,name,*args],
                          cwd=base,capture_output=True)
            self.assertEqual(proc.returncode,expected,proc.stdout + proc.stderr)
        for level in ("L0","L1","L2","L3","L4"):
            b = plan([level,RECORDER])[1]
            folder = base/"results"/("gpt_"+level)
            folder.mkdir(parents=True)
            write(folder/"run_info.json",dict(level=level,app=dict(package=RECORDER),device=dict(serial="mock")))
            write(folder/"cases.json",b)
            if level=="L4":
                run("report",level,expected=1)
                run("discover",level,"搜索","返回","点击返回","列表可见")
                b = read(folder/"cases.json")
            for c in b["cases"]:
                d = folder/"cases"/c["id"]
                d.mkdir(parents=True)
                size = b["strategy"].get("min_screens",{}).get(c["id"],1)
                names = [f"{i+1:02d}.png" for i in range(size)]
                for name in names:
                    (d/name).write_bytes(sample())
                write(d/"verdict.json",dict(id=c["id"],actual="test",screens=names,verdict="PASS"))
            if level=="L4":
                run("finish",level,"目标完成","外设未测")
            run("report",level)
            run("verify",level)
            if level=="L4":
                self.assertEqual(load_cases(folder/"generated_cases.md")[0][0]["id"],"EX-001")
            write(folder/"coverage.json",{})
            run("verify",level,expected=1)
