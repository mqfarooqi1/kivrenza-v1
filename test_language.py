import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import kivrenza
from kivrenza_play import execute
from kvz_language import analyse

ROOT = Path(__file__).resolve().parent
EXAMPLE = (ROOT / "decisions.kvz").read_text()


class LanguageTests(unittest.TestCase):
    def test_exact(self):
        source = (ROOT / "metrics.kvz").read_text() + """
let result = improvement(10, 21)
when result > 0.20 {
    reveal "pass #1"
} otherwise {
    reveal 1 / 0
}
"""
        report = analyse(source, ROOT)
        self.assertEqual(report["results"]["result"]["mean"], "11/21")
        self.assertEqual(report["outputs"]["0"]["value"], "pass #1")

    def test_decimal_tie(self):
        report = analyse('when 0.1 + 0.2 > 0.3 {\n reveal "wrong"\n} otherwise {\n reveal "tie"\n}', ROOT)
        self.assertEqual(report["outputs"]["0"]["value"], "tie")

    def test_probability(self):
        for threshold, expected in [("0.80", True), ("0.90", False)]:
            report = analyse(EXAMPLE.replace("0.80", threshold), ROOT)
            self.assertAlmostEqual(report["results"]["confidence"]["value"], .841344746)
            decision = next(iter(report["decisions"].values()))
            self.assertEqual(decision["passed"], expected)
            self.assertEqual(decision["signed_margin"] > 0, expected)
            self.assertEqual(report["outputs"]["1"]["sd"], 15)

    def test_shared_noise(self):
        source = "define diff(a,b) {\n return a-b\n}\nx : uncertain = 3 +/- 1\nlet y = diff(x,x)"
        self.assertEqual(analyse(source, ROOT)["results"]["y"]["sd"], 0)

    def test_rejections(self):
        for source in ['import "../metrics.kvz"', 'import "decisions.kvz"',
                       'let x = unknown(1)', 'import "metrics.kvz"\nlet x = improvement(1)',
                       'x : uncertain = 1 +/- 1\nlet y = x*x',
                       EXAMPLE.replace("confidence > 0.80", "gain > 10"),
                       EXAMPLE.replace("0.80", "1.01")]:
            with self.subTest(source=source), self.assertRaises(ValueError):
                analyse(source, ROOT)

    def test_playground_module_boundary(self):
        with self.assertRaisesRegex(ValueError, "bundled"):
            execute({"source": 'import "decisions.kvz"'})

    def test_verify_module_bytes(self):
        with tempfile.TemporaryDirectory() as folder:
            program = Path(folder) / "main.kvz"
            program.write_text(EXAMPLE)
            module = program.with_name("metrics.kvz")
            module.write_bytes((ROOT / module.name).read_bytes())
            report = program.with_suffix(".json")
            report.write_text(json.dumps(kivrenza.run(program, workers=1)))
            cmd = [sys.executable, str(ROOT / "kivrenza.py"), str(program), "--verify", str(report)]
            subprocess.run(cmd, capture_output=True, check=True)
            module.write_bytes(module.read_bytes() + b"\n# revision\n")
            result = subprocess.run(cmd, capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(b"Report mismatch", result.stderr)
