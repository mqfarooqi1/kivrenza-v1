import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import kivrenza

ROOT = Path(__file__).resolve().parent


class Specification(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "example.kvz"
        (self.path.parent / "appointments.csv").write_bytes((ROOT/"appointments.csv").read_bytes())
        spec = (ROOT/"SPEC.md").read_text(encoding="utf-8-sig")
        self.csv, self.model, self.worlds = re.findall(r"```kivrenza\n(.*?)```", spec, re.S)

    def evaluate(self, source):
        self.path.write_text(source, encoding="utf-8")
        return kivrenza.run(self.path, workers=1)

    def test_csv_example(self):
        r = self.evaluate(self.csv)
        self.assertEqual((r["minimum"], r["previous"], r["current"], r["outcome"]),
                         (2, "16", "20", "tie"))

    def test_model_example(self):
        r = self.evaluate(self.model)["results"]
        self.assertEqual((r["saved"]["mean"], r["saved"]["sd"]), ("5", 5))
        self.assertAlmostEqual(r["improved"]["value"], 0.841344746)

    def test_world_example(self):
        r = self.evaluate(self.worlds)["worlds"]["expanded"]
        self.assertEqual(r["spare"]["delta_mean"], "10")
        self.assertAlmostEqual(r["covered"]["delta_pp"], 13.5905122, places=5)

    def test_precedence_and_deterministic_tie(self):
        r = self.evaluate("x : estimate = 12 / 3 / 2 + 3 * 4\np : probability = x > 14")["results"]
        self.assertEqual((r["x"]["mean"], r["p"]["value"]), ("14", 0))

    def test_invalid_programs(self):
        for source in [self.csv.replace("mean", "min", 1),
                       self.model + "bad : estimate = improved + 1",
                       self.worlds.replace("extends baseline", "extends expanded"),
                       self.model + self.worlds]:
            with self.subTest(source=source), self.assertRaises(ValueError):
                self.evaluate(source)

    def test_cli_failure(self):
        self.path.write_text("x : estimate = 1 / 0", encoding="utf-8")
        p = subprocess.run([sys.executable, str(ROOT/"kivrenza.py"), str(self.path), "--json"],
                           capture_output=True)
        self.assertEqual(p.returncode, 2)
        self.assertFalse(p.stdout)
        self.assertIn(b"nonzero", p.stderr)
