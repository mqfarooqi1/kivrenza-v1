import json
import subprocess
import sys
import unittest

from kivrenza import run, index_budget
from kvz_performance import profile, stage


class PerformanceTests(unittest.TestCase):
    def test_report_and_storage(self):
        baseline = run("impact.kvz")
        for threshold in (0, 16):
            with index_budget(threshold):
                result = profile(lambda: run("impact.kvz"))
            self.assertEqual(result["report"], baseline)
            stats = result["performance"]
            self.assertEqual(stats["sqlite_index_bytes"] > 0, threshold == 0)
            self.assertEqual(set(stats["stage_seconds"]), {"indexing", "grouping", "other"})
            self.assertAlmostEqual(sum(stats["stage_seconds"].values()), stats["seconds"])
            self.assertTrue(stats["recommendations"])

    def test_cli(self):
        out = subprocess.run([sys.executable, "-B", "kivrenza.py", "sales.kvz", "--performance"],
                             capture_output=True, check=True, text=True)
        result = json.loads(out.stdout)
        self.assertEqual(result["report"], run("sales.kvz"))
        self.assertIn("grouping started", out.stderr)
        self.assertTrue(result["performance"]["recommendations"])
        self.assertNotIn("indexing", result["performance"]["stage_seconds"])

    def test_reset(self):
        events = []
        with self.assertRaises(ValueError):
            profile(lambda: int("bad"), events.append)
        with stage("later"):
            pass
        self.assertEqual(events, ["execution started"])

    def test_integer_and_fraction_accumulators(self):
        from kvz_stream import State
        from kvz_pipeline import _number
        from fractions import Fraction
        state = State(1, "counts")
        for i, token in enumerate(["-20", "+01", "10", "0.25"], 1):
            state.add(i, {"x": token}, {"x": {"sum", "min", "max"}}, _number)
            if i == 3:
                self.assertEqual(state.result("mean", "x"), Fraction(-3))
        self.assertEqual(state.result("mean", "x"), Fraction(-35, 16))
        self.assertEqual(state.result("min", "x"), -20)
        self.assertEqual(state.result("max", "x"), 10)
