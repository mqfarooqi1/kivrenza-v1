from collections import Counter
from fractions import Fraction as F
from itertools import combinations_with_replacement, product
from pathlib import Path
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest

import kivrenza
from kvz_challenge import challenge, replay

ROOT = Path(__file__).resolve().parent
DEMO = ROOT / "challenge.kvz"


def brute(data, ref, op, budget, lo, hi, delta):
    # Independent search over actual post-edit samples. Keep a survivor.
    best = budget + 1
    for actions in product(range(4), repeat=len(data)):
        changes = sum(a != 0 for a in actions)
        if changes >= best:
            continue
        rows = [x + (0, delta, -delta)[a] for x, a in zip(data, actions) if a != 3]
        if not rows:
            continue
        for k in range(best - changes):
            for endpoint in (lo, hi):
                mean = (sum(rows) + k * endpoint) / (len(rows) + k)
                if (mean >= ref if op == "<" else mean <= ref):
                    best = min(best, changes + k)
    return best if best <= budget else None


class ChallengeTests(unittest.TestCase):
    def test_grid(self):
        for size in (1, 2, 3):
            for xs in combinations_with_replacement(map(F, [-3, -1, 0, 2, 4]), size):
                for op, ref, delta, bounds in product("<>", [F(0), F(1,2)], [F(0), F(1), F(3,2)],
                                                     [(-2, 3), (0, 0), (-1, 0)]):
                    lo, hi = map(F, bounds)
                    freq = Counter(xs)
                    expected = brute(xs, ref, op, 4, lo, hi, delta)
                    r = challenge(freq, ref, op, 4, lo, hi, delta)
                    self.assertEqual(r["minimum"], expected, (xs, op, ref, delta, bounds))
                    mean = replay(freq, r["edits"])
                    self.assertEqual(mean, F(r["current"]))
                    self.assertEqual(mean >= ref if op == "<" else mean <= ref, expected is not None)
                    if expected:
                        self.assertGreater(F(r["previous_margin"]), 0)
                        self.assertEqual(sum(e["count"] for e in r["edits"].values()), expected)

    def test_mixed(self):
        r = kivrenza.run(DEMO)
        self.assertEqual((r["minimum"], r["previous"], r["current"]), (2, "37/2", "20"))
        self.assertEqual([e["action"] for e in r["edits"].values()], ["remove", "correct"])

    def test_large_bound(self):
        r = challenge(Counter({F(0): 1}), F(1), "<", 10**12, F(0), F(1)+F(1,10**12), F(0))
        self.assertEqual(r["minimum"], 10**12)
        self.assertEqual(len(r["edits"]), 1)

    def test_validations(self):
        source = DEMO.read_text()
        for old,new in [("mean","median"),("and 22","and -2"),("to 3","to -3"),("challenge faster","challenge other")]:
            with self.assertRaises(ValueError):
                kivrenza.run_text(source.replace(old,new), base_dir=ROOT)

    def test_sql(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        kivrenza.register_sqlite(db, DEMO.read_text())
        r = json.loads(db.execute("WITH t(y,x) AS (VALUES(2026,17),(2026,20),(2026,0),(2025,18),(2025,22)) SELECT kivrenza_claim(y,x) FROM t").fetchone()[0])
        self.assertEqual(r["evidence_sha256"], kivrenza.run(DEMO)["evidence_sha256"])
        self.assertEqual(r["edits"], kivrenza.run(DEMO)["edits"])

    def test_verify(self):
        with tempfile.TemporaryDirectory() as tmp:
            saved = Path(tmp)/"report.json"
            cmd = [sys.executable, str(ROOT/"kivrenza.py"), str(DEMO)]
            saved.write_bytes(subprocess.check_output(cmd + ["--json"]))
            check = cmd + ["--verify", str(saved)]
            self.assertEqual(subprocess.run(check, capture_output=True).returncode, 0)
            data = json.loads(saved.read_bytes())
            data["edits"]["0"]["value"] = "999"
            saved.write_text(json.dumps(data))
            self.assertEqual(subprocess.run(check, capture_output=True).returncode, 2)
