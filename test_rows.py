import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from kivrenza import run
from kivrenza_play import execute

ROOT = Path(__file__).resolve().parent


def check(body, csv="days\n10\n12\n", prefix=""):
    return execute({"source": prefix+'each "demo.csv" {\n'+body+'\n}',
                    "upload": {"name": "demo.csv", "content": csv}})


class RowTests(unittest.TestCase):
    def test_example(self):
        report = run(ROOT/"rows.kvz", workers=1)
        table = report["tables"]["3"]
        self.assertEqual(table["counts"]["7"], {"condition": "extra > 0", "passed": 3, "failed": 3})
        self.assertEqual(table["rows"]["4"]["outputs"]["2"]["value"], "Within target")
        self.assertEqual(list(report["results"]), ["target"])

    def test_functions_and_scope(self):
        report = check("let gain = improvement(days, previous)\nreveal gain",
                       prefix='import "metrics.kvz"\nlet previous = 20\n')
        rows = report["tables"]["3"]["rows"]
        self.assertEqual([r["results"]["gain"]["mean"] for r in rows.values()], ["1/2", "2/5"])

    def test_probability_per_row(self):
        report = check("let total = days + delay\nrisk : probability = total > 10\n"
                       "when risk > 0.5 {\n reveal risk\n}", prefix="delay : uncertain = 0 +/- 1\n")
        rows = report["tables"]["2"]["rows"]
        self.assertFalse(rows["1"]["outputs"])
        self.assertGreater(rows["2"]["outputs"]["0"]["value"], .97)

    def test_schema(self):
        for data, message in [("days,days\n1,2", "unique"), ("days\n1\nNA", "row 2, column days"),
                              ("days\n", "at least one"), ("days\n1,2", "expected 1 fields"),
                              ("days\n1\n\n", "row 2"), ("days\nNaN", "decimal")]:
            with self.subTest(data=data), self.assertRaisesRegex(ValueError, message):
                check("reveal days", data)

    def test_diagnostics(self):
        with self.assertRaisesRegex(ValueError, "row 1: line 2: .*Did you mean days"):
            check("reveal dayz")
        with self.assertRaisesRegex(ValueError, "conflicts"):
            check("reveal days", prefix="let days = 1\n")
        with self.assertRaisesRegex(ValueError, "top level"):
            check('import "metrics.kvz"')

    def test_verify_changed_csv(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)/"appointments.csv"
            source = Path(tmp)/"rows.kvz"
            source.write_bytes((ROOT/source.name).read_bytes())
            data.write_bytes(b"year,days\n2026,10\n")
            saved = source.with_suffix(".json")
            saved.write_text(json.dumps(run(source, workers=1)))
            cmd = [sys.executable, str(ROOT/"kivrenza.py"), str(source), "--verify", str(saved)]
            subprocess.run(cmd, check=True, capture_output=True)
            data.write_bytes(b"year,days\n2026,10.0\n")
            self.assertIn(b"Report mismatch", subprocess.run(cmd, capture_output=True).stderr)
