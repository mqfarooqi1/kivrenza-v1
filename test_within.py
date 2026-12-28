import json
import random
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from fractions import Fraction as F
from pathlib import Path

import kivrenza

ROOT = Path(__file__).resolve().parent
SOURCE = (ROOT/"within.kvz").read_text()
BASIC = SOURCE.replace(" at least 2 each", "")
DATA = [(2026, 6, "a"), (2025, 5, "a"), (2026, 26, "b"), (2025, 25, "b")]


class Within(unittest.TestCase):
    def test_reversal(self):
        w = kivrenza.run(ROOT/"within.kvz")["within"]
        self.assertEqual(w["mean_change"], dict(total="-11", within="1", mix="-12"))
        for key in ("mean","median"):
            self.assertTrue(w["summary"][key]["full_reversal"])

    def test_incomplete(self):
        for src,rows in [(SOURCE,DATA),(BASIC,DATA[:-1])]:
            w = kivrenza.run_rows(src,rows)["within"]
            self.assertNotIn("mean_change",w)
            self.assertIsNone(w["summary"]["mean"]["holds_in_all"])
            self.assertFalse(w["summary"]["mean"]["full_reversal"])
        self.assertEqual(w["cells"]["1"]["status"], "missing group")

    def test_tie(self):
        w = kivrenza.run_rows(BASIC, DATA[:2]+[(2026,25,"b"),DATA[3]])["within"]
        self.assertEqual(w["summary"]["mean"]["ties"],1)
        self.assertFalse(w["summary"]["mean"]["full_reversal"])

    def test_joint_and_trial(self):
        src = BASIC.replace("within clinic","within clinic, zone")+"try up to 10 more at 40\n"
        rows = [(k, v, "North", z) for k,v,z in DATA]
        rows[0] = (2026, 4, "North","a")
        w = kivrenza.run_rows(src,iter(rows))["within"]
        self.assertEqual(w["cells"]["0"]["answers"]["mean"]["minimum"],1)
        self.assertEqual(w["total"],2)
        self.assertEqual(w,kivrenza.run_rows(src,reversed(rows))["within"])

    def test_bad_inputs(self):
        for tail in ["clinic, clinic", "year", "days", "clinic at least 0 each"]:
            with self.assertRaises(ValueError):
                kivrenza.run_rows(BASIC.replace("within clinic","within "+tail),DATA)
        for bad in [(2026,4), (2026,4,None), (2026,4," ")]:
            with self.assertRaises(ValueError):
                kivrenza.run_rows(BASIC,[*DATA,bad])

    def test_sql(self):
        db=sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("create table visits(year,days,clinic)")
        db.executemany("insert into visits values (?,?,?)",DATA)
        kivrenza.register_sqlite(db,BASIC)
        r=db.execute("select kivrenza_claim(year,days,clinic) from visits").fetchone()[0]
        self.assertEqual(json.loads(r),kivrenza.run_rows(BASIC,DATA))

    def test_evidence_detects_swaps(self):
        swapped = [(k,x,("a" if z=="b" else "b") if k==2026 else z) for k,x,z in DATA]
        a,b = [kivrenza.run_rows(BASIC,rows) for rows in (DATA,swapped)]
        self.assertEqual(a["answers"],b["answers"])
        self.assertNotEqual(a["within"]["evidence_sha256"],b["within"]["evidence_sha256"])

    def test_decomposition_independent(self):
        # Average both sequences: change weights first or change rates first.
        rng = random.Random(47)
        for _ in range(300):
            rows=[]
            for zone in range(rng.randint(1,6)):
                for year in (2025,2026):
                    rows.extend((year,rng.randint(-20,20),zone) for i in range(rng.randint(1,10)))
            def estimate(rate_year, mix_year):
                sample=[z for k,x,z in rows if k==mix_year]
                def rate(z):
                    xs=[x for k,x,g in rows if k==rate_year and g==z]
                    return F(sum(xs),len(xs))
                return sum(map(rate,sample))/len(sample)
            d=kivrenza.run_rows(BASIC,rows)["within"]["mean_change"]
            x,y=2026,2025
            expected=(estimate(x,y)-estimate(y,y)+estimate(x,x)-estimate(y,x))/2
            self.assertEqual(F(d["within"]),expected)
            self.assertEqual(F(d["mix"]),estimate(x,x)-estimate(y,y)-expected)

    def test_verify_report(self):
        cmd=[sys.executable,str(ROOT/"kivrenza.py"),str(ROOT/"within.kvz")]
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"report.json"
            path.write_bytes(subprocess.check_output(cmd+["--json"]))
            check=cmd+["--verify",str(path)]
            self.assertEqual(subprocess.run(check,capture_output=True).returncode,0)
            report=json.loads(path.read_bytes())
            report["within"]["mean_change"]["mix"]="0"
            path.write_text(json.dumps(report))
            self.assertEqual(subprocess.run(check,capture_output=True).returncode,2)
