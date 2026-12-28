from fractions import Fraction
from hashlib import sha256
from itertools import combinations, product
import json
from pathlib import Path
import unittest

import kivrenza
from kivrenza_verify import canonical, verify, recompute_paired
from kvz_frontend import inspect_source

RAW = Path("paired.csv").read_bytes()
BLOB = Path("paired.evidence.json").read_bytes()
CODE = Path("paired.kvz").read_text()


class PairedEvidence(unittest.TestCase):
    def test_files(self):
        self.assertTrue(inspect_source(CODE)["evidence"])
        self.assertEqual(kivrenza.export_evidence("paired.kvz"), BLOB)
        self.assertNotIn(b"improved_ids", BLOB)
        self.assertNotIn(b"csv_base64", BLOB)
        result = verify(BLOB, RAW, sha256(BLOB).hexdigest())
        self.assertEqual(result["removed"], [1, 2])
        embedded = kivrenza.export_evidence("paired.kvz", True)
        self.assertEqual(verify(embedded), result)
        for args in [(BLOB,), (BLOB, RAW+b"\n"), (embedded, RAW+b"\n"), (BLOB, RAW, "0"*64)]:
            with self.assertRaises(ValueError):
                verify(*args)

    def test_rehashed_fabrications(self):
        for section, key, value in [
            ("result", "removed", [2, 1]), ("result", "minimum", 1),
            ("result", "first_tie", None), ("result", "current", "0"),
            ("result", "start_only", 0), ("result", "improved", 3),
            ("comparison", "limit", True), ("comparison", "floor", 3),
            ("comparison", "better", "higher"), ("comparison", "period", "days"),
            ("comparison", "unexpected", True)]:
            payload = json.loads(BLOB)["payload"]
            payload[section][key] = value
            altered = canonical(dict(payload=payload, sha256=sha256(canonical(payload)).hexdigest()))
            with self.subTest(key=key), self.assertRaises(ValueError):
                verify(altered, RAW)

    def test_invalid_csv(self):
        spec = json.loads(BLOB)["payload"]["comparison"]
        for raw in (RAW.replace(b"days", b"year"), RAW.replace(b",A", b", A"),
                    RAW.replace(b",A", b","), RAW.replace(b"10,", b"NaN,"),
                    RAW.replace(b"2026", b"2027"), RAW+b"2026,4\n"):
            with self.assertRaises(ValueError):
                recompute_paired(spec, raw)

    def test_independent_subsets(self):
        spec = json.loads(BLOB)["payload"]["comparison"]
        for xs in product((-2, 0, 1), repeat=4):
            rows = [(year, v, i) for i,x in enumerate(xs)
                    for year,v in [(2025, 10), (2026, 10), (2026, 10+x)]]
            raw = ("year,days,patient_id\n" + "".join("%s,%s,%s\n" % r for r in rows)).encode()
            for floor, limit, better in product((1, 2, 4), (0, 1, 4), ("higher", "lower")):
                code = CODE.replace("least 2", f"least {floor}").replace("up to 2", f"up to {limit}")
                report = kivrenza.run_rows(code.replace("lower", better), reversed(rows))
                checked = recompute_paired(dict(spec, limit=limit, floor=floor, better=better), raw)
                removed = [e["pair_number"] for e in report["edits"].values()]
                self.assertEqual(checked["removed"], removed)
                for key in checked.keys()-{"removed"}:
                    self.assertEqual(checked[key], report[key])
                minimum = tie = None
                if sum(xs):
                    for k in range(min(limit, 4-floor)+1):
                        best = min(sum(xs)*sum(kept) for kept in combinations(xs, 4-k))
                        if best < 0:
                            minimum = k
                            break
                        if best == 0 and tie is None:
                            tie = k
                self.assertEqual((checked["minimum"], checked["first_tie"]), (minimum, tie))
                kept = [x for i,x in enumerate(xs, 1) if i not in removed]
                self.assertEqual(Fraction(checked["current"]), Fraction(sum(kept), 2*len(kept)))
