"""Independent exact rank checks, including reuse by root and subgroup."""
from collections import Counter
from fractions import Fraction as F
from pathlib import Path
import random
import unittest

from kivrenza import run_rows
from kvz_performance import profile
from kvz_rank import RankIndex

MEASURES = ["mean", "sum", "median", "min", "max"] + [
    f"p{i}" for i in range(0, 101, 4)]
SOURCE = 'from "sample.csv"\nask ' + ", ".join(MEASURES) + (
    ' of days by year\nis 2026 below 2025?\ntry up to 5000 more at 40\n')
ROWS = [(2026, 2), (2026, 2), (2026, 6), (2025, 3), (2025, 8)]


class RankIndexTests(unittest.TestCase):
    def test_shared_index_against_expansion(self):
        rng = random.Random(613)
        for _ in range(80):
            sample = [F(rng.randint(-30, 30), 7) for _ in range(rng.randint(1, 80))]
            value = F(rng.randint(-30, 30), 7)
            freq = Counter(sample)
            index = RankIndex(iter(sorted(freq.items())))
            freq.clear()
            for q in range(101):
                curve = index.curve(q, value)
                for k in (0, 1, 2, 7, 30):
                    expanded = sorted(sample + [value]*k)
                    i, rem = divmod(q*(len(expanded)-1),100)
                    expected = expanded[i]
                    if rem:
                        expected += F(rem,100)*(expanded[i+1]-expanded[i])
                    self.assertEqual(curve(k), expected)

    def test_large_virtual_insertion_without_materialising(self):
        index = RankIndex.from_sample([F(0), F(2)])
        self.assertEqual(index.curve(50, F(1))(10**12), F(1))
        self.assertEqual(index.curve(0, F(1))(10**12), F(0))
        self.assertEqual(index.curve(100, F(1))(10**12), F(2))

    def test_reuse_and_report_invariance(self):
        result = profile(lambda: run_rows(SOURCE, ROWS))
        self.assertEqual(result["report"], run_rows(SOURCE, ROWS))
        perf = result["performance"]
        self.assertEqual(perf["rank_index"], dict(builds=2,distinct_values=4,observations=5))
        self.assertIn("frequency_index", perf["stage_seconds"])
        self.assertAlmostEqual(sum(perf["stage_seconds"].values()), perf["seconds"])
        self.assertEqual(len(result["report"]["answers"]), len(MEASURES))

    def test_no_rank_index_for_mean_sum(self):
        src = SOURCE.replace(", ".join(MEASURES), "mean, sum")
        result = profile(lambda: run_rows(src, ROWS))
        self.assertEqual(result["performance"]["rank_index"]["builds"], 0)
        self.assertNotIn("frequency_index", result["performance"]["stage_seconds"])

    def test_subgroup_reuse(self):
        src = Path("within.kvz").read_text().replace("mean, median", ", ".join(MEASURES))
        src = src.replace(" at least 2 each", "")
        rows = [(2026, 6, "a"), (2025, 5, "a"), (2026, 26, "b"), (2025, 25, "b")]
        result = profile(lambda: run_rows(src, rows))
        self.assertEqual(result["report"], run_rows(src, rows))
        self.assertEqual(result["performance"]["rank_index"]["builds"], 6)
        self.assertEqual(result["performance"]["rank_index"]["observations"], 8)
