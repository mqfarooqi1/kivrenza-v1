from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
import json

from kivrenza import run, run_rows, export_evidence, run_text
from kvz_frontend import expand_challenge, inspect_source
from kvz_data import columns

SHORT = Path("short.kvz").read_text(encoding="utf-8")


class ShortTests(TestCase):
    def test_shared_cases(self):
        for text, line in json.loads(Path("short_cases.json").read_text()):
            if line:
                with self.assertRaisesRegex(ValueError, f"Line {line}:"):
                    inspect_source(text)
            else:
                self.assertEqual(inspect_source(text)["form"], "reversal")

    def test_same_evidence(self):
        a, b = run("short.kvz"), run("reversal.kvz")
        self.assertNotEqual(a.pop("program_sha256"), b.pop("program_sha256"))
        self.assertEqual(a, b)
        self.assertEqual(export_evidence("short.kvz"), export_evidence("reversal.kvz"))
        with patch.object(Path, "open", side_effect=AssertionError):
            self.assertEqual(columns(SHORT), ("year", "days"))
            expanded = expand_challenge(SHORT)
        self.assertEqual(expanded, Path("reversal.kvz").read_text())

    def test_tie_and_direction(self):
        src = SHORT.replace("2026", '"North #1"').replace("below","above")
        rows = [("North #1",2),("North #1",1),("North #1",-1),("2025",0)]
        for code in (src, expand_challenge(src)):
            result = run_rows(code, rows)
            self.assertEqual((result["first_tie"],result["minimum"]), (1,2))
            self.assertEqual(result["current"], "-1")
        self.assertIsNone(run_rows(src.replace("2 records","1 record"), rows)["minimum"])

    def test_three_views(self):
        q = run_text(SHORT.split("challenge")[0])["answers"]["mean"]["values"]
        rows = run_text('take "reversal.csv"\nsummarise by year {\n average = mean(days)\n}\nreveal')["pipeline"]["rows"]
        self.assertEqual(q, {r["values"]["year"]:r["values"]["average"] for r in rows.values()})
        self.assertEqual(q, run_text(SHORT)["means"])
        with self.assertRaisesRegex(ValueError, "distinct"):
            inspect_source(SHORT.replace("2026","2025"))
        with self.assertRaisesRegex(ValueError, "mean alone"):
            inspect_source(SHORT.replace("mean","mean, median"))
