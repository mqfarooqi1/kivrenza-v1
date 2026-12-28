import unittest
from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path

from kvz_batch import _numpy, costs
from kvz_pipeline import analyse
from kvz_performance import profile
from benchmark_batch import scalar
from benchmark_planner import PROGRAM


class PlannerTests(unittest.TestCase):
    def compare(self, data):
        with TemporaryDirectory(dir=".") as folder:
            base = Path(folder)
            (base/"data.csv").write_text("team,sales,units\n"+data)
            with patch("kvz_stream.dispatch", scalar):
                expected = analyse(PROGRAM, base)
            with patch("kvz_stream.cold_small", return_value=False):
                result = profile(lambda: analyse(PROGRAM, base))
            self.assertEqual(result["report"], expected)
            return result["performance"]["decisions"]

    def test_share_and_change_scale(self):
        decisions = self.compare("A,1.23,-2\nB,-0.02,3\n"*4096+"A,2,4.50\n"*8192+"A,.5,7\n")
        path = "vector" if _numpy() is not None else "no_numpy"
        self.assertEqual(decisions[path]["measured_columns"], 2)
        self.assertEqual(decisions[path]["rows"], 16384)
        self.assertEqual(decisions["small"]["rows"], 1)

    def test_last_column_range(self):
        result = self.compare("A,1.25,2\n"*2047+"A,1.25,9223372036854775807\n")
        self.assertEqual(result["range"]["rows"], 2048)

    def test_last_column_mixed(self):
        result = self.compare("A,1.25,2\n"*2047+"A,1.25,0.333\n")
        self.assertEqual(result["format"]["rows"], 2048)

    def test_cost(self):
        scalar_cost, vector_cost = costs(8192, 10, 2)
        self.assertLess(vector_cost, scalar_cost)
        result = self.compare("".join(f"T{i},1.25,2\n" for i in range(2048)))
        self.assertEqual(result["many_groups"]["rows"], 2048)

    def test_startup(self):
        with patch("kvz_stream.cold_small", return_value=True):
            result = profile(lambda: analyse(PROGRAM.replace("data.csv", "portfolio.csv"), Path(".")))
        self.assertEqual(result["performance"]["decisions"]["startup"]["rows"], 4)
