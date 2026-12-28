from fractions import Fraction as F
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from kivrenza_play import GALLERY, execute

SOURCE = GALLERY["examples"]["risk.kvz"]
SMALL = SOURCE.replace("safest solution", "smallest change")
ROOT = Path(__file__).resolve().parent


def goal(src=SOURCE):
    return execute(dict(source=src))["pipeline"]["goal"]


def integrated_cdf(z):
    # Independent Simpson integration of the standard normal density.
    n = 2000
    h = z/n
    area = sum((1 if i in (0,n) else 4 if i%2 else 2)*math.exp(-(i*h)**2/2)
               for i in range(n+1))
    return .5 + area*h/(3*math.sqrt(2*math.pi))


class RiskTests(unittest.TestCase):
    def test_profile(self):
        g = goal()
        r = g["risk"]
        self.assertEqual(g["total"],"6536")
        self.assertAlmostEqual(float(F(r["minimum_pct"])),18.540338,places=4)
        for plan in [r["original"],r["chosen"],r["minimum"],*(a["risk"] for a in g["alternatives"].values())]:
            z = (float(F(plan["mean"])) - 5000)/800
            self.assertAlmostEqual(plan["success"], integrated_cdf(z),places=11)
            self.assertAlmostEqual(plan["success"]+plan["failure"],1)
        self.assertAlmostEqual(r["minimum"]["success"],.95)

    def test_smallest_and_safest(self):
        small = goal(SMALL)
        self.assertEqual(small["risk"]["chosen"]["bound"],"5000")
        self.assertEqual(small["max_change_pct"],small["risk"]["minimum_pct"])
        self.assertGreater(goal()["risk"]["chosen"]["success"],small["risk"]["chosen"]["success"])
        self.assertEqual(goal(SMALL.replace("95%", "50%"))["max_change_pct"],"3700/377")

    def test_unreachable(self):
        for src in (SOURCE, SMALL):
            g = goal(src.replace("95%", "99%"))
            self.assertEqual(g["status"],"infeasible")
            self.assertNotIn("minimum",g["risk"])
            self.assertGreater(F(g["remaining"]),0)
            self.assertLess(g["risk"]["best"]["success"],.99)

    def test_upper(self):
        for level in (50, 75, 90, 95, 98, 99):
            for sign,op in [(1,">="),(-1,"<=")]:
                g = goal(SMALL.replace(">= 5000",op+" 3520").replace("95%",str(level)+"%"))
                r = g["risk"]
                z = sign*(float(F(g["total"]))-3520)/800
                self.assertAlmostEqual(integrated_cdf(z),level/100,places=11)
                self.assertEqual(r["chosen"]["bound"],"3520")

    def test_already_met(self):
        g = goal(SMALL.replace("5000","1000"))
        self.assertEqual(g["status"],"already met")
        self.assertEqual(g["total"],"3520")
        self.assertEqual(goal(SOURCE.replace("5000","1000"))["total"],"6536")

    def test_tiny_tail(self):
        g = goal(SOURCE.replace("800","150"))
        self.assertGreater(g["risk"]["chosen"]["failure"],0)
        self.assertLess(g["risk"]["chosen"]["failure"],1e-20)

    def test_errors(self):
        for old,new in [("95%","100%"),("95%","49%"),("800","0"),("800","-5"),
                        ("confidence 95%",""),("uncertainty 800",""),
                        ("confidence 95%","confidence 95%\n confidence 85%"),
                        ("uncertainty 800","uncertainty 800\n uncertainty 1"),
                        ("revenue - cost","revenue * cost")]:
            with self.subTest(new=new), self.assertRaises(ValueError):
                goal(SOURCE.replace(old,new))

    def test_verify(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)/"risk.kvz"
            p.write_text(SOURCE)
            p.with_name("sales.csv").write_bytes((ROOT/"sales.csv").read_bytes())
            cmd = [sys.executable,str(ROOT/"kivrenza.py"),str(p)]
            saved = p.with_suffix(".json")
            saved.write_bytes(subprocess.check_output(cmd+["--json"]))
            subprocess.run(cmd+["--verify",str(saved)],check=True,capture_output=True)
            p.write_text(SOURCE.replace("800","810"))
            self.assertNotEqual(subprocess.run(cmd+["--verify",str(saved)],capture_output=True).returncode,0)
