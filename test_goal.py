from fractions import Fraction as F
from itertools import product
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from kivrenza_play import GALLERY, execute

PROGRAM = GALLERY["examples"]["achieve.kvz"]
ROOT = Path(__file__).resolve().parent


def goal(program=PROGRAM, data=None):
    req = dict(source=program)
    if data is not None:
        req["upload"] = dict(name="sales.csv",content="revenue,cost\n"+data)
    return execute(req)["pipeline"]["goal"]


class GoalTests(unittest.TestCase):
    def test_sales(self):
        g = goal()
        self.assertEqual(g["total"],"5000")
        self.assertEqual(g["max_change_pct"], "3700/377")
        self.assertEqual(g["alternatives"]["cost"]["total"],"4676")
        self.assertFalse(g["alternatives"]["cost"]["feasible"])
        self.assertEqual(g["alternatives"]["revenue"]["total"],"5000")
        r,c = [F(g["adjustments"][k]["percent"])/100 for k in ("revenue","cost")]
        self.assertEqual(9300*(1+r)-5780*(1+c),5000)

    def test_unreachable_and_met(self):
        g = goal(PROGRAM.replace("5000","7000"))
        self.assertEqual((g["status"],g["total"],g["remaining"]), ("infeasible","6536","464"))
        g = goal(PROGRAM.replace("5000","3000"))
        self.assertEqual((g["status"],g["max_change_pct"]),("already met","0"))

    def test_upper_bound(self):
        g = goal(PROGRAM.replace(">= 5000","<= 40"),"100,50")
        self.assertEqual(g["total"],"40")
        self.assertEqual(g["adjustments"]["cost"]["percent"],"20/3")

    def test_flat_and_zero_limit(self):
        g = goal(PROGRAM.replace("revenue - cost","revenue - revenue"),"100,30")
        self.assertEqual((g["status"],g["total"],g["max_change_pct"]),("infeasible","0","0"))
        self.assertEqual(goal(PROGRAM.replace("20%","0%"))["total"],"3520")

    def test_fixed_cohort_and_chain(self):
        src = PROGRAM.replace("derive profit = revenue - cost",
            "keep revenue > 0\nderive gross = revenue * 2\nderive profit = gross - cost")
        g = goal(src.replace("5000","170"),"100,50\n-10,1")
        self.assertEqual((g["count"],g["total"],g["max_change_pct"]),(1,"170","8"))

    def test_grid_search(self):
        # Independent integer-percentage enumeration for exactly attainable targets.
        for a,b in [(80,20),(-80,20),(20,-80),(-20,-80)]:
            for step in [1,4,9,15,20]:
                for op,sign in [(">=",1),("<=",-1)]:
                    target = a-b+sign*step
                    src = PROGRAM.replace(">= 5000",f"{op} {target}")
                    g = goal(src,f"{a},{b}")
                    smallest = min(max(abs(i),abs(j)) for i,j in product(range(-20,21), repeat=2)
                                   if sign*(a*(100+i)-b*(100+j)-100*target)>=0)
                    self.assertEqual(F(g["max_change_pct"]),smallest)
                    self.assertEqual(F(g["total"]),target)

    def test_invalid(self):
        for old,new in [("revenue - cost","revenue * cost"),("revenue - cost","revenue / cost"),
                        ("adjust cost","adjust revenue"),("adjust cost","adjust profit"),
                        ("20%","101%"),("limit change to 20%",""),("find smallest change",""),
                        ("profit >=","cost >="),("adjust revenue","adjust reveneu")]:
            with self.subTest(new=new), self.assertRaises(ValueError):
                goal(PROGRAM.replace(old,new))

    def test_verify_limit(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d)/"achieve.kvz"
            src.write_text(PROGRAM)
            data = src.with_name("sales.csv")
            data.write_bytes((ROOT/"sales.csv").read_bytes())
            cmd = [sys.executable,str(ROOT/"kivrenza.py"),str(src)]
            saved = src.with_suffix(".json")
            saved.write_bytes(subprocess.check_output(cmd+["--json"]))
            subprocess.run(cmd+["--verify",str(saved)],check=True,capture_output=True)
            src.write_text(PROGRAM.replace("20%","19%"))
            self.assertNotEqual(subprocess.run(cmd+["--verify",str(saved)],capture_output=True).returncode,0)
            self.assertEqual(data.read_bytes(),(ROOT/"sales.csv").read_bytes())
