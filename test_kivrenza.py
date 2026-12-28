import unittest
from pathlib import Path
from fractions import Fraction as F
from itertools import product
from tempfile import TemporaryDirectory
from kivrenza import solve, run

demo = Path(__file__).with_name("demo.kvz")


class Tests(unittest.TestCase):
    def test_demo(self):
        r = run(demo)
        self.assertEqual((r["minimum"], r["previous_mean"], r["outcome"]), (2,"16","tie"))

    def test_against_enumeration(self):
        for t,n,b,v,op,limit in product(range(-5,6),range(1,5),range(-2,3),
                                       range(-3,4), "<>", [0,1,6]):
            actual = solve(F(t,3), n, F(b,2), op, F(v,3), limit)
            def holds(i):
                m = F(t+i*v, 3*(n+i))
                return m < F(b,2) if op == "<" else m > F(b,2)
            expected = next((i for i in range(limit+1) if not holds(i)), None)
            self.assertEqual(actual["minimum"], expected, (t,n,b,v,op,limit))

    def test_invalid(self):
        with TemporaryDirectory() as d:
            path = Path(d)/"test.kvz"
            path.write_text(demo.read_text().replace("breakpoint faster","breakpoint other"))
            with self.assertRaisesRegex(ValueError, "Invalid program"):
                run(path)
            path.write_text(demo.read_text())
            for data in ["year,days\n2026,1", "year,days\n2026,", "year,days,days", "year,days\n2026,NaN"]:
                path.with_name("appointments.csv").write_text(data)
                with self.assertRaises(ValueError):
                    run(path)
