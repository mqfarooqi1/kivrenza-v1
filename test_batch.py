from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from kvz_batch import LIMIT, _numpy
from kvz_performance import profile
from kvz_pipeline import analyse
from benchmark_batch import SOURCE, scalar


class BatchTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory(dir=".")
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)

    def compare(self, rows):
        (self.base / "data.csv").write_bytes(("team,amount\n"+rows).encode())
        with patch("kvz_stream.dispatch", scalar):
            expected = analyse(SOURCE, self.base)
        result = profile(lambda: analyse(SOURCE, self.base))
        self.assertEqual(expected, result["report"])
        return result["performance"]["batches"]

    def test_switch(self):
        rows = ("001,-1.25\n1,+1.25\n"*(LIMIT//2) + "001,2\n"*LIMIT
                + "001,.0003\n" + "1,1.00\n"*(LIMIT-1) + "1,2.03\n"*LIMIT + "001,-1\n")
        counts = self.compare(rows)
        self.assertEqual(counts["format"], 1)
        self.assertEqual(counts["small"], 1)
        self.assertEqual(counts["vector" if _numpy() is not None else "no_numpy"], 3)

    def test_overflow(self):
        counts = self.compare("X,9223372036854775807\n"*1200)
        self.assertEqual(counts, {"range": 1})

    def test_python_merge_above_int64(self):
        self.compare("x,1000000000000000\n"*(2*LIMIT))

    def test_optional(self):
        with patch("kvz_batch._numpy", return_value=None):
            self.assertEqual(self.compare("x,1\n"*1500), {"no_numpy": 1})

    def test_cardinality(self):
        self.assertEqual(self.compare("".join(f"G{i},1\n" for i in range(1100))),
                         {"many_groups": 1})

    def test_invalid_after_batch(self):
        for tail, message in [("X,bad\n", "row 8193, column amount"),
                              ("X\n", "row 8193: expected 2 fields")]:
            (self.base/"data.csv").write_text("team,amount\n"+"X,1\n"*LIMIT+tail)
            with self.assertRaisesRegex(ValueError, message):
                analyse(SOURCE, self.base)
