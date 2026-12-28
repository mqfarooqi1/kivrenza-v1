import json
from itertools import combinations, product
from pathlib import Path
import sqlite3
import unittest

import kivrenza
from kvz_frontend import inspect_source, parse_source

CODE = Path("paired.kvz").read_text()
PRIVATE = CODE.replace("show who improved\n", "")


class PairedTests(unittest.TestCase):
    def test_example(self):
        r = kivrenza.run("paired.kvz")
        self.assertEqual((r["matched"], r["start_only"], r["end_only"]), (4, 1, 1))
        self.assertEqual(r["improved_ids"], ["A", "B"])
        self.assertEqual((r["mean_change"], r["first_tie"], r["minimum"], r["current"]),
                         ("-2", 1, 2, "1"))
        self.assertEqual(inspect_source(CODE)["columns"], ("year", "days", "patient_id"))
        self.assertEqual(kivrenza.run_text(CODE.replace("lower", "higher"))["improved_ids"], ["C"])
        self.assertIsNone(kivrenza.run_text(CODE.replace("least 2", "least 3"))["minimum"])

    def test_sqlite(self):
        rows = [(2025, "1.1", "secret1"), (2026, "1.2", "secret1"),
                (2026, "2.4", "secret1"), (2025, "2", "secret2"), (2026, "2", "secret2")]
        expected = kivrenza.run_rows(PRIVATE, rows)
        self.assertNotIn("secret", json.dumps(expected))
        self.assertEqual(expected["mean_change"], "7/20")
        db = sqlite3.connect(":memory:")
        try:
            kivrenza.register_sqlite(db, PRIVATE)
            db.execute("CREATE TABLE visits(y, d, id)")
            db.executemany("INSERT INTO visits VALUES(?,?,?)", reversed(rows))
            actual = db.execute("SELECT kivrenza_claim(y,d,id) FROM visits").fetchone()[0]
            self.assertEqual(json.loads(actual), expected)
        finally:
            db.close()

    def test_invalid(self):
        for code in (CODE.replace("2026", "2025"), CODE.replace("patient_id", "year"),
                     CODE.replace("lower", "small"), CODE.replace("least 2", "least 0"),
                     CODE + "unexpected"):
            with self.assertRaises(ValueError):
                parse_source(code)
        for rows in ([], [(2025, 1, "A"), (2026, 1, "B")], [(2026, 1, " ")],
                     [(2026, "bad", "A")], [(2025, 1, "A"), (2026, 1, "A")]):
            with self.assertRaises(ValueError):
                kivrenza.run_rows(CODE, rows)

    def test_all_subsets(self):
        for xs in product((-2, 0, 1), repeat=4):
            rows = [(year, value, i) for i, x in enumerate(xs)
                    for year, value in [(2025, 10), (2026, 9+x), (2026, 11+x)]]
            for floor, limit in product((1, 2, 4), (0, 1, 3)):
                code = PRIVATE.replace("least 2", f"least {floor}").replace("up to 2", f"up to {limit}")
                r = kivrenza.run_rows(code, rows)
                minimum = tie = None
                if sum(xs):
                    for k in range(min(limit, 4-floor)+1):
                        margins = [sum(xs)*sum(kept) for kept in combinations(xs, 4-k)]
                        if min(margins) < 0:
                            minimum = k
                            break
                        if 0 in margins and tie is None:
                            tie = k
                self.assertEqual((r["minimum"], r["first_tie"]), (minimum, tie))
                self.assertGreaterEqual(r["remaining_target"], floor)
