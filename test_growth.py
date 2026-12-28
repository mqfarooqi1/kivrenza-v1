from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import kivrenza
from kivrenza_play import execute
from kvz_source import format_source

CODE = Path("growth.kvz").read_text()
HEADER = CODE.split("sales =")[0]


class GrowthTests(unittest.TestCase):
    def test_example(self):
        report = kivrenza.run("growth.kvz")
        self.assertEqual(report, kivrenza.run_text(CODE))
        outputs = report["outputs"]
        self.assertEqual([x["mean"] for x in outputs.values()], ["50", "125/6", "700/29"])
        trace = outputs["0"]["explanation"]
        self.assertEqual(trace["inputs"]["previous"]["mean"], "120")
        self.assertEqual(trace["passed"], ["previous != 0"])
        self.assertEqual(trace["return_line"], 3)
        self.assertNotIn("explanation", outputs["1"])
        self.assertEqual(format_source(CODE), CODE)

    def test_reuse(self):
        code = HEADER + "let a = growth(1, 2)\nx = [growth(2, 3), a, 25]\nshow growth across x\nexplain result"
        out = kivrenza.run_text(code)["outputs"]
        self.assertEqual([x["mean"] for x in out.values()], ["100", "-75"])
        self.assertTrue(all("explanation" in x for x in out.values()))

    def test_modules(self):
        with TemporaryDirectory() as folder:
            for ext in ("kvz",):
                path = Path(folder)/("local_growth_test."+ext)
                path.write_text(HEADER)
                code = f'import "{path.name}"\nshow growth from 0.1 to 0.3\nexplain result'
                item = kivrenza.run_text(code, base_dir=folder)["outputs"]["0"]
                self.assertEqual(item["mean"], "200")
                self.assertEqual(item["explanation"]["source"], path.name)
                with self.assertRaisesRegex(ValueError, "bundled"):
                    execute({"source":code})

    def test_errors(self):
        for code, reason in [("define f from x to y", "F101"), ("explain result", "F102"),
                             ("s = [2]", "F103"), ("show growth from 1", "F104"),
                             ("define f(x) {\nreturn x\n}\nshow f from 1 to 2", "F105"),
                             ("s = [1,0,3]\nshow growth across s", "pair 2.*previous != 0"),
                             ("s = [2,3]\nlet s = 3", "duplicate"),
                             ("show growt from 1 to 2", "Did you mean growth")]:
            with self.subTest(code=code), self.assertRaisesRegex(ValueError, reason):
                kivrenza.run_text(HEADER+code)

    def test_existing_function(self):
        code = "define diff(a,b) {\nreturn b-a\n}\nx : uncertain = 4 +/- 1\nshow diff from x to x"
        self.assertEqual(kivrenza.run_text(code)["outputs"]["0"]["sd"], 0)
