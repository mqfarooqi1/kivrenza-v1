from pathlib import Path
import json
import unittest
from kvz_frontend import inspect_source
from kivrenza import run_text


class MeasureTests(unittest.TestCase):
    def test_cases(self):
        for measures, code, fix in json.loads(Path("measure_cases.json").read_text()):
            with self.subTest(measures=measures):
                source = f'# title\nfrom "reversal.csv"\n   ask {measures} of days by year # note\nis 2026 below 2025?'
                if not code:
                    run_text(source)
                    continue
                with self.assertRaises(ValueError) as failure:
                    inspect_source(source)
                message = str(failure.exception)
                self.assertIn(f"Line 3 [{code}]", message)
                if fix:
                    corrected = message.split("Did you mean: ")[1].splitlines()[0]
                    self.assertIn(fix, corrected)
                    run_text(source.replace(f"ask {measures} of days by year", corrected))
                else:
                    self.assertNotIn("Did you mean", message)

    def test_challenge(self):
        source = Path("short.kvz").read_text().replace("mean", "avrage")
        with self.assertRaisesRegex(ValueError, "AX101"):
            run_text(source)
