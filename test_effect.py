from fractions import Fraction as F
from itertools import product
from pathlib import Path
import tempfile
import unittest

import kivrenza
from kvz_effect import tipping

ROOT = Path(__file__).resolve().parent
SOURCE = (ROOT / "effect.kvz").read_text()


def vertices(weights, effects):
    # Independent oracle for three strata. On the line where effect is
    # zero, the piecewise linear distance is minimized at a boundary
    # or at a kink where one final weight equals its original value.
    if len(set(effects)) == 1:
        return None if effects[0] else F(0)
    candidates = []
    for i in range(3):
        j, k = (i+1) % 3, (i+2) % 3
        if effects[j] == effects[k]:
            continue
        for fixed in (F(0), weights[i]):
            w = [F(0)] * 3
            w[i] = fixed
            w[j] = (-fixed*effects[i] - (1-fixed)*effects[k]) / (effects[j]-effects[k])
            w[k] = 1-fixed-w[j]
            if min(w) >= 0:
                candidates.append(sum(abs(x-y) for x,y in zip(w,weights))/2)
    return min(candidates, default=None)


class EffectTests(unittest.TestCase):
    def evaluate(self, rows, source=SOURCE):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp)/"routing.csv").write_text("difficulty,new_route,delivered,zone\n"+rows)
            return kivrenza.run_text(source, base_dir=tmp)

    def test_reversal(self):
        r = kivrenza.run(ROOT/"effect.kvz")
        self.assertEqual((r["crude"], r["adjusted"], r["reversal"]), ("-1/10","1/8",True))
        self.assertEqual((r["standardized0"], r["standardized1"]), ("1/2","5/8"))
        self.assertEqual(r["mix_distance"], "1/6")
        self.assertEqual(r["strata"]["1"]["tie_weight"], "2/3")

    def test_oracle(self):
        for counts in product(range(1,4), repeat=3):
            w = [F(x,sum(counts)) for x in counts]
            for d in product([F(x,2) for x in range(-2,3)], repeat=3):
                self.assertEqual(tipping(w,d)[0], vertices(w,d), (w,d))

    def test_overlap(self):
        r = self.evaluate("a,0,1,x\na,1,0,x\nb,1,1,x\n")
        self.assertIsNone(r["adjusted"])
        self.assertEqual((r["lower"],r["upper"]), ("-2/3","-1/3"))
        self.assertEqual(r["min_arm_count"], 0)
        r = self.evaluate("a,0,0,x\n")
        self.assertIsNone(r["crude"])
        self.assertEqual((r["lower"],r["upper"]), ("0","1"))

    def test_joint_strata(self):
        r = self.evaluate("a,0,0,x\na,1,1,x\na,1,0,y\na,0,1,y\n",
                          SOURCE.replace("by difficulty","by difficulty, zone"))
        self.assertEqual((r["mix_distance"],len(r["strata"])), ("0",2))

    def test_invalid(self):
        for bad in ("", "a,0,2,x", "a,1,,x", ",1,0,x", "a,0,1,x,other"):
            with self.assertRaises(ValueError):
                self.evaluate(bad)
        with self.assertRaises(ValueError):
            self.evaluate("a,0,1,x",SOURCE.replace("by difficulty","by delivered"))

    def test_equivalent_order(self):
        rows = ["a,0,0,x", "a,1,1,x", "b,1,1,x", "b,0,0,x"]
        a,b = [self.evaluate("\n".join(order)) for order in (rows, reversed(rows))]
        self.assertEqual(a["mix_status"], "no feasible tie")
        self.assertEqual(dict(a, csv_sha256=b["csv_sha256"]), b)
