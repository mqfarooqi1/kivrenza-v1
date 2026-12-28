from pathlib import Path
import unittest

from kivrenza import run, run_text
from kivrenza_play import execute, GALLERY
from kvz_contract import _rule


class TypedTests(unittest.TestCase):
    def test_formats(self):
        for kind, good, bad in [
            ("money", ["0", "+1.0", "-0.02"], ["1.", "1.001", "$1", "1e3", " 2"]),
            ("integer", ["-2", "0001"], ["1.5", "2.0", "1e3"]),
            ("date", ["2000-02-29"], ["1900-02-29", "2025-13-01", "20240101"]),
            ("email", ["a+b@sub.example.org"], ["a..b@example.org", "x@-a.co", "a@b", "x@@a.co"])]:
            _, check = _rule("x is "+kind, ["x"], [])
            for value in good:
                self.assertIsNone(check(value))
            for value in bad:
                self.assertEqual(check(value), "invalid "+kind)

    def test_evidence(self):
        path = Path("typed.csv")
        original = path.read_bytes()
        result = run("typed.kvz")["pipeline"]
        self.assertEqual(original, path.read_bytes())
        audit = result["contract"]
        self.assertEqual((audit["accepted"], audit["quarantined"], audit["violations"]), (2,4,8))
        self.assertEqual(len(audit["suggestions"]), 7)
        self.assertNotIn("@", str(audit))
        self.assertEqual(result["rows"]["1"]["source_rows"], "1, 6")
        self.assertEqual(result["rows"]["1"]["values"]["total"], "63/5")
        self.assertEqual(execute({"source": GALLERY["examples"]["typed.kvz"]})["pipeline"], result)

    def test_opt_in(self):
        src = GALLERY["examples"]["typed.kvz"]
        with self.assertRaisesRegex(ValueError, "Confirm the currency"):
            run_text(src.replace("quarantine", ""))
        with self.assertRaisesRegex(ValueError, "once each"):
            run_text(src.replace("explain", "suggest repair"))
        result = run_text(src.replace("on violation", "on failure").replace("suggest repair", ""))
        self.assertNotIn("suggestions", result["pipeline"]["contract"])
