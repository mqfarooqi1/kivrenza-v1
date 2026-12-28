"""Compare the language and its portable evidence with exhaustive SQLite results."""
import csv
from fractions import Fraction
from contextlib import closing
from pathlib import Path
import sqlite3
import unittest

import kivrenza
from kivrenza_verify import verify

ROOT = Path(__file__).parent


def alternatives():
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE observations(id INTEGER PRIMARY KEY, year INTEGER, days INTEGER)")
        with (ROOT/"threshold.csv").open(encoding="utf-8", newline="") as source:
            db.executemany("INSERT INTO observations VALUES (?,?,?)",
                           ((i, row["year"], row["days"])
                            for i, row in enumerate(csv.DictReader(source), 1)))
        return list(db.execute((ROOT/"threshold.sql").read_text(encoding="utf-8")))


class ThresholdTests(unittest.TestCase):
    def test_exact_minimum(self):
        rows = alternatives()
        self.assertEqual(len(rows), 7)
        self.assertEqual(sum(r[-1] == "tie" for r in rows), 1)
        reversals = [row for row in rows if row[-1] == "reversal"]
        self.assertEqual(reversals, [(2, 3, 4, 14, 1, "reversal")])
        k, a, b, total, count, _ = reversals[0]
        result = verify(kivrenza.export_evidence(ROOT/"threshold.kvz"),
                        (ROOT/"threshold.csv").read_bytes())
        self.assertEqual(result["minimum"], k)
        self.assertEqual(result["removed"], [a,b])
        self.assertEqual(result["after"], str(Fraction(total, count)))
        self.assertEqual(result["first_tie"], 1)

    def test_one_record_budget(self):
        src = (ROOT/"threshold.kvz").read_text().replace("2 records","1 record")
        report = kivrenza.run_text(src, base_dir=ROOT)
        self.assertIsNone(report["minimum"])
        self.assertEqual(report["first_tie"], 1)
        self.assertEqual(report["current"], "10")
