import json
from pathlib import Path
import sqlite3
import unittest

import kivrenza

ROOT = Path(__file__).resolve().parent
CLAIM = (ROOT / "demo.kvz").read_text()
ROWS = [(2025, 18), (2025, 22), (2026, 8), (2026, 10), (2026, 12), (2026, 10)]


class Interop(unittest.TestCase):
    def test_paths_and_rows(self):
        expected = kivrenza.run_text(CLAIM, base_dir=ROOT)
        claim = CLAIM.replace("appointments.csv", "does-not-exist.csv")
        actual = kivrenza.run_rows(claim, ((str(k), f"{x}.00") for k, x in reversed(ROWS)))
        self.assertIsNone(actual["csv_sha256"])
        self.assertNotEqual(expected["program_sha256"], actual["program_sha256"])
        for key in ("contract_sha256", "group_sha256", "evidence_sha256", "minimum", "outcome"):
            self.assertEqual(expected[key], actual[key])

    def test_changes(self):
        base = kivrenza.run_rows(CLAIM, ROWS)
        extra = kivrenza.run_rows(CLAIM, ROWS + [(2026, 10)])
        changed = kivrenza.run_rows(CLAIM.replace("40", "45"), ROWS)
        self.assertEqual(base["means"], extra["means"])
        self.assertNotEqual(base["evidence_sha256"], extra["evidence_sha256"])
        self.assertEqual(base["group_sha256"]["2025"], extra["group_sha256"]["2025"])
        self.assertEqual(base["group_sha256"], changed["group_sha256"])
        self.assertNotEqual(base["contract_sha256"], changed["contract_sha256"])

    def test_sql_groups(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("CREATE TABLE visits(site, year, days)")
        kivrenza.register_sqlite(db, CLAIM)
        for site, data in [("a", ROWS), ("b", ROWS + [(2026, 40)])]:
            db.executemany("INSERT INTO visits VALUES (?,?,?)", [(site, *r) for r in data])
        out = [json.loads(r[0]) for r in db.execute(
            "SELECT kivrenza_claim(year,days) FROM visits GROUP BY site ORDER BY site")]
        self.assertEqual([r["minimum"] for r in out], [2, 1])
        self.assertEqual(out[0], kivrenza.run_rows(CLAIM, ROWS))
        self.assertIsNone(db.execute("SELECT kivrenza_claim(year,days) FROM visits WHERE 0").fetchone()[0])
        with self.assertRaises(sqlite3.OperationalError):
            db.execute("SELECT kivrenza_claim(year, NULL) FROM visits").fetchone()

    def test_invalid_rows(self):
        for rows in [[("a", None)], [(1,)], ["12"], [], [(None, 5)]]:
            with self.assertRaises(ValueError):
                kivrenza.run_rows(CLAIM, rows)
        with self.assertRaises(ValueError):
            kivrenza.run_rows("x : estimate = 2", ROWS)

    def test_every_statistic(self):
        for stat in ("mean", "median", "min", "max", "sum", "p90"):
            program = CLAIM.replace("mean", stat)
            csv = kivrenza.run_text(program, base_dir=ROOT)
            rows = kivrenza.run_rows(program, ROWS)
            self.assertEqual(dict(csv, csv_sha256=None), rows)
    def test_answer_can_hide_data_change(self):
        first = kivrenza.run_rows(CLAIM, ROWS)
        second = kivrenza.run_rows(CLAIM, [(2025, 19), (2025, 21)] + ROWS[2:])
        self.assertEqual(kivrenza.compare_claims(first, second),
                         dict(same_contract=True, changed_groups=["2025"], same_answer=True))
        self.assertEqual(first["evidence_sha256"],
                         "f3eebb3cbe0576c6d6c6dd8a1764f4a5f63d892837b2a54fd227e6c1f422b462")
