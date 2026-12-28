from fractions import Fraction
from itertools import combinations, product
from pathlib import Path
import unittest

from kivrenza import run, run_rows
from kvz_challenge import replay_rows, reversal


class ReversalTests(unittest.TestCase):
    def test_exhaustive(self):
        cases = 0
        for n in range(1, 6):
            for values in product(map(Fraction, [-2, -1, 0, 1, 2]), repeat=n):
                if not sum(values):
                    continue
                op = "<" if sum(values) < 0 else ">"
                best = next((k for k in range(1, n)
                             if any(sum(kept)*sum(values) < 0
                                    for kept in combinations(values, n-k))), None)
                for budget in (0, 1, n):
                    report = reversal(list(enumerate(values, 1)), Fraction(), op, budget)
                    self.assertEqual(report["minimum"], best if best and best <= budget else None)
                    cases += 1
        self.assertEqual(cases, 10242)

    def test_tie_then_reversal(self):
        data = [(1, Fraction(-2)), (2, Fraction(-1)), (3, Fraction(1))]
        for limit, expected in [(1, None), (2, 2)]:
            report = reversal(data, Fraction(), "<", limit)
            self.assertEqual(report["first_tie"], 1)
            self.assertEqual(report["minimum"], expected)

    def test_record_identity(self):
        src = Path("reversal.kvz").read_text()
        rows = [(2025,10), (2026,5), (2026,5), (2026,13)]
        result = run_rows(src, rows)
        self.assertEqual(result["edits"]["1"]["record"], 2)
        self.assertEqual(result["minimum"], 2)
        with self.assertRaises(ValueError):
            replay_rows([(2,Fraction(7)), (3,Fraction(5))], result["edits"])
        with self.assertRaises(ValueError):
            run_rows(src, [(2025,10),(2026,10)])

    def test_example(self):
        path = Path("reversal.csv")
        before = path.read_bytes()
        result = run("reversal.kvz")
        self.assertEqual(result["edits"]["1"]["record"], 3)
        self.assertEqual(result["current"], "21/2")
        self.assertEqual(result["minimum"], 1)
        self.assertEqual(path.read_bytes(), before)

    def test_verify_rejects_stale_data_and_tampering(self):
        import kivrenza
        import contextlib
        import io
        import json
        import sys
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        with TemporaryDirectory(dir=".") as folder:
            src = Path(folder)/"reversal.kvz"
            data = Path(folder)/"reversal.csv"
            for file in (src, data):
                file.write_bytes(Path(file.name).read_bytes())
            saved = Path(folder)/"result.json"
            report = run(src)
            saved.write_text(json.dumps(report))
            with patch.object(sys, "argv", ["kivrenza", str(src), "--verify", str(saved)]), \
                    contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                kivrenza.main()
                report["edits"]["1"]["record"] = 4
                saved.write_text(json.dumps(report))
                with self.assertRaises(SystemExit):
                    kivrenza.main()
                saved.write_text(json.dumps(run(src)))
                data.write_bytes(data.read_bytes().replace(b"2026,6", b"2026,7"))
                with self.assertRaises(SystemExit):
                    kivrenza.main()
