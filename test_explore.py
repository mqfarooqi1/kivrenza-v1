from collections import Counter
from fractions import Fraction as F
from pathlib import Path
import csv
import json
import random
import sqlite3
import subprocess
import sys
import tempfile
import unittest

import kivrenza
from kvz_explore import deletion_range

ROOT = Path(__file__).resolve().parent
PROGRAM = ROOT/"explore.kvz"
SRC = PROGRAM.read_text()
with (ROOT/"service.csv").open() as file:
    ROWS = list(csv.reader(file))[1:]


class Explore(unittest.TestCase):
    def test_demo(self):
        e=kivrenza.run(PROGRAM)["explore"]
        self.assertEqual(e["difference"],"-11")
        self.assertEqual(e["ranked"],2)
        c=e["candidates"]
        self.assertEqual(c["clinic"]["mean_change"]["mix"],"-12")
        self.assertTrue(c["clinic"]["summary"]["mean"]["full_reversal"])
        self.assertEqual(c["shift"]["rank"],2)
        self.assertIsNone(c["channel"]["rank"])
        self.assertEqual(c["clinic"]["cells"]["0"]["delete_one"]["status"],"coverage fragile")

    def test_independent_queries(self):
        src=SRC+"try up to 4 more at 30\n"
        e=kivrenza.run_rows(src, iter(ROWS))["explore"]
        self.assertEqual(e,kivrenza.run_rows(src,reversed(ROWS))["explore"])
        for i,dim in enumerate(["clinic","shift","channel"],2):
            single=src.replace("explore clinic, shift, channel","within "+dim)
            w=kivrenza.run_rows(single,((r[0],r[1],r[i]) for r in ROWS))["within"]
            c=e["candidates"][dim]
            for key in ["evidence_sha256","summary","compared","covered"]:
                self.assertEqual(c[key],w[key])
            for key,cell in w["cells"].items():
                self.assertEqual(cell.get("answers"),c["cells"][key].get("answers"))

    def test_all_deletions(self):
        rng=random.Random(2026)
        for _ in range(500):
            a,b=([F(rng.randrange(-20,21),rng.randrange(1,9))
                  for i in range(rng.randrange(2,12))] for k in range(2))
            def gap(l,r):
                return sum(l)/len(l)-sum(r)/len(r)
            trial=[gap(a[:i]+a[i+1:],b) for i in range(len(a))]
            trial.extend(gap(a,b[:i]+b[i+1:]) for i in range(len(b)))
            r=deletion_range({"a":Counter(a),"b":Counter(b)},"a","b",1)
            self.assertEqual(r["stable"],all(x*gap(a,b)>0 for x in trial))
            for key,fn in [("low",min),("high",max)]:
                witness=r[key]
                x,y=a.copy(),b.copy()
                (x if witness["group"]=="a" else y).remove(F(witness["removed"]))
                self.assertEqual(gap(x,y),fn(trial))
                self.assertEqual(F(witness["difference"]),fn(trial))

    def test_ties_and_constants(self):
        rows=[(a,b,k,k,"same") for a,b,k,*_ in ROWS]
        c=kivrenza.run_rows(SRC,rows)["explore"]["candidates"]
        self.assertEqual(c["clinic"]["rank"],1)
        self.assertEqual(c["shift"]["rank"],1)
        self.assertEqual(c["channel"]["status"],"constant column")

    def test_invalid(self):
        for text in [SRC.replace("mean, ",""),SRC.replace("shift","clinic"),
                     SRC.replace("2 each","0 each"),SRC.replace("clinic","days")]:
            with self.assertRaises(ValueError):
                kivrenza.run_rows(text,ROWS)

    def test_sqlite(self):
        db=sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("CREATE TABLE visits(y,d,c,s,h)")
        db.executemany("INSERT INTO visits VALUES(?,?,?,?,?)",ROWS)
        kivrenza.register_sqlite(db,SRC)
        result=db.execute("SELECT kivrenza_claim(y,d,c,s,h) FROM visits").fetchone()[0]
        self.assertEqual(json.loads(result),kivrenza.run_rows(SRC,ROWS))

    def test_recompute(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"report.json"
            cmd=[sys.executable,str(ROOT/"kivrenza.py"),str(PROGRAM)]
            path.write_bytes(subprocess.check_output(cmd+["--json"]))
            check=cmd+["--verify",str(path)]
            self.assertEqual(subprocess.run(check,capture_output=True).returncode,0)
            report=json.loads(path.read_bytes())
            report["explore"]["ranked"]=0
            path.write_text(json.dumps(report))
            self.assertEqual(subprocess.run(check,capture_output=True).returncode,2)
