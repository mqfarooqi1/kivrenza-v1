import random
import statistics
import unittest
from fractions import Fraction as F
from pathlib import Path
from tempfile import TemporaryDirectory
from kivrenza import run, first_failure, quantile_curve


class StatisticsTests(unittest.TestCase):
    def test_interpolation_dip(self):
        curve = quantile_curve([0, 100], 25, 30)
        self.assertEqual(first_failure(curve, 20, ">", 100)["minimum"], 1)

    def test_virtual_rows(self):
        rng = random.Random(42)
        for _ in range(500):
            data = [F(rng.randrange(-10, 11), 2) for _ in range(rng.randrange(1, 10))]
            v = F(rng.randrange(-10, 11), 2)
            q = rng.randrange(101)
            curve = quantile_curve(data, q, v)
            expected = []
            for k in range(10):
                rows = data + [v]*k
                if not q or q == 100 or len(rows) == 1:
                    x = max(rows) if q else min(rows)
                else:
                    x = statistics.quantiles(rows,n=100,method="inclusive")[q-1]
                expected.append(x)
                self.assertEqual(curve(k), x)
            for b in (expected[1], F(0), expected[5]):
                for op in "<>":
                    failures = [i for i,x in enumerate(expected)
                                if (x >= b if op == "<" else x <= b)]
                    self.assertEqual(first_failure(curve,b,op,9)["minimum"],
                                     failures[0] if failures else None)

    def test_programs(self):
        root = Path(__file__).parent
        with TemporaryDirectory() as d:
            p = Path(d)/"check.kvz"
            (p.parent/"appointments.csv").write_bytes((root/"appointments.csv").read_bytes())
            for stat,k in dict(mean=2,median=4,p90=1,min=None,max=1,sum=0,p0=None,p100=1).items():
                p.write_text((root/"demo.kvz").read_text().replace("mean",stat))
                self.assertEqual(run(p)["minimum"], k)
            p.write_text((root/"demo.kvz").read_text().replace("mean","p101"))
            with self.assertRaises(ValueError):
                run(p)

    def test_large_limit(self):
        curve = quantile_curve([1,2,3],50,10)
        self.assertEqual(first_failure(curve,8,"<",10**12)["minimum"],4)
