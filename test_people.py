from itertools import combinations, product
from pathlib import Path
import unittest

import kivrenza
from kivrenza_verify import recompute, verify
from kvz_frontend import expand_challenge, inspect_source

SOURCE = Path("people.kvz").read_text()


class People(unittest.TestCase):
    def test_visits(self):
        for code in (SOURCE, expand_challenge(SOURCE)):
            r = kivrenza.run_text(code)
            self.assertEqual((r["minimum"], r["current"], r["previous"]), (2, "23/2", "8"))
            self.assertEqual(inspect_source(code)["columns"], ("year", "days", "patient_id"))
        blob = kivrenza.export_evidence("people.kvz", True)
        self.assertEqual(blob, Path("people.evidence.json").read_bytes())
        self.assertEqual(verify(blob)["removed"], [1, 3, 5, 2])
        self.assertEqual(verify(kivrenza.export_evidence("people.kvz", False),
                                Path("visits.csv").read_bytes())["remaining_target"], 2)
        self.assertIsNone(kivrenza.run_text(SOURCE.replace("least 2", "least 3"))["minimum"])

    def test_invalid(self):
        for code in (SOURCE.replace("patient_id", "year"), SOURCE.replace("least 2", "least 5"),
                     SOURCE.replace("least 2 people", "least 2 records"), SOURCE.split("identify")[0]):
            with self.assertRaises(ValueError):
                kivrenza.run_text(code)
        for bad in ("", " ", " A"):
            with self.assertRaises(ValueError):
                kivrenza.run_rows(SOURCE, [(2026, 1, bad), (2025, 10, "B")])

    def test_optional_floor(self):
        r = kivrenza.run_text(SOURCE.split("retain")[0].replace("2 people", "1 person"))
        self.assertEqual((r["minimum_retained"], r["current"]), (1, "8"))

    def test_exhaustive(self):
        ids = "ABACD"
        for xs in product((-2, 0, 1), repeat=len(ids)):
            if sum(xs) == 0:
                continue
            sign = 1 if sum(xs) < 0 else -1
            rows = [(2026, x, k) for x, k in zip(xs, ids)] + [(2025, 0, "A")]
            raw = ("year,days,id\n" + "".join("%s,%s,%s\n" % r for r in rows)).encode()
            for floor, budget in product((1, 2, 4), (0, 1, 3)):
                code = SOURCE.replace("patient_id", "id").replace("least 2", f"least {floor}")
                code = code.replace("up to 2", f"up to {budget}")
                if sign < 0:
                    code = code.replace("below", "above")
                expected = tie = None
                for k in range(min(4-floor, budget)+1):
                    best = max(sign * sum(x for x, i in zip(xs, ids) if i not in removed)
                               for removed in combinations("ABCD", k))
                    if best > 0:
                        expected = k
                        break
                    if best == 0 and tie is None:
                        tie = k
                result = kivrenza.run_rows(code, rows)
                spec = dict(group="year", field="days", identity="id", target="2026",
                            reference="2025", operator=result["operator"], limit=budget,
                            minimum_retained=floor)
                check = recompute(spec, raw)
                for r in (result, check):
                    self.assertEqual((r["minimum"], r["first_tie"]), (expected, tie))
                self.assertEqual(check["after"], result["current"])
                self.assertEqual(check["removed"], [e["record"] for e in result["edits"].values()])
