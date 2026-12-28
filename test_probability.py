import unittest
from pathlib import Path
from kivrenza import run
from kvz_probability import analyse


class ProbabilityTests(unittest.TestCase):
    def test_shared(self):
        r = run(Path(__file__).with_name("uncertainty.kvz"))["results"]
        self.assertEqual(r["saved"]["sd"], 5)
        self.assertAlmostEqual(r["improved"]["value"], 0.841344746068543)
        self.assertEqual(r["five_days"]["value"], 0.5)

    def test_reuse(self):
        r = analyse("x: uncertain = -2 ± 3\ny: estimate = (x+x)/2\np: probability = y < x")["results"]
        self.assertEqual(r["y"]["sd"], 3)
        self.assertEqual(r["p"]["value"], 0)

    def test_exact(self):
        r = analyse("x: uncertain = 0.1 +/- 0\np: probability = x + 0.2 > 0.3")["results"]
        self.assertEqual(r["p"]["value"], 0)

    def test_tail(self):
        r = analyse("x: uncertain = 0 +/- 1\np: probability = x > 10")["results"]
        self.assertAlmostEqual(r["p"]["value"]*1e24, 7.61985302416)

    def test_invalid(self):
        for line in ["y: estimate = x*x","y: estimate = 1/x","x: estimate = 1",
                     "y: uncertain = 1 +/- -1","y: estimate = f(x)",
                     "p: probability = x < z","p: probability = x > 1 > 0"]:
            with self.subTest(line=line), self.assertRaisesRegex(ValueError, "line 2"):
                analyse("x: uncertain = 1 +/- 1\n"+line)
