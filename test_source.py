import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from kivrenza_play import execute, GALLERY
from kvz_source import format_source, statements
from test_release_candidate import report_digest

ROOT = Path(__file__).resolve().parent
# SHA-256 of Kivrenza reports for the v0.19 playground examples.
BASELINE = {
    "challenge.kvz": "c023ee42265b15b1afa2347261f1b79f50dc838bf029f2c4cf134b30e0c7d8f2",
    "demo.kvz": "fe6198f137976d3044fab9d2274bc364e2ae8d4cc5b21143a54e2c41ac88b96a",
    "effect.kvz": "e4fe4446707b4d69c8cbade3f110bdb0c75c7ae7880133d067d48d8d156c851b",
    "median.kvz": "eaf07cb363cadbd8d48055316c9a27ac4c138b5465a4f5536ba9153116a51146",
    "p90.kvz": "1a275ff523341b4d99527f2f0d4715a4f4ac61bc6f4a1da87fbd977d41760df1",
    "uncertainty.kvz": "b45007fdbc64b08f1fc1dbe0befb258bda2c287cd0923ee63db70a5c5dbc3c5b",
    "worlds.kvz": "cac6bed25c27cb8f7424c7db8cd4d8e4282a508fe867bee8a032bc60c6c08de5",
    "ask.kvz": "bca13a244a6ab56aeac26fd58e9c9d9ea78acfde2dc7aac5280c96204878c7d3",
    "within.kvz": "ec99e174449ab17d658f1c78bddb27935c47bec8fb2d9972c04a48cba47afde5",
    "explore.kvz": "f52d22fcb6e0bf2857dbc10d048250cb2f9005f4ac1da0622d8ac36e120b8754",
    "decisions.kvz": "a744714c48c863038f63ea736de680db8bdccdb7720c6615e934915ba11f8238",
    "rows.kvz": "7f48d687eebe8a1635d741a0688ff0b7be8f7686361ba2f949d2e64eec38c751",
    "sales.kvz": "17ecbdc4ee58ed2e3973f463f503d3fa8242ef9a66b1ddc7c433ee2e9f2f8182",
    "tickets.kvz": "5218d7fab705ec0dba8ccfd39a29567dc2cf93ab237fa8163c4ead7e25367f04",
    "orders.kvz": "62520277d1436714467a5f7574feaaa79ab443c2625c9f511089cce2547f2ebf",
    "ranking.kvz": "1722be3eb0a9e215a01549be071a3aa0dc3510a70f44b79ffe2837d5d26f98da",
    "chart.kvz": "dcd4ecd8ecc967fb914b6c2260e558628e73c4468bab73a4462a7964d7b230a6"
}


# These archived full-report digests come from a Linux math library.
LINUX_GAUSSIAN = {
    "uncertainty.kvz": "7e1f4a4623f49cf627c0c18f824c10d84bfe3dcb14d677f096288df30361e66c",
    "worlds.kvz": "092d0184f97de5449bb55dd0a591d77eba6b0d66773b78ae02fa18ff6014c6f0",
    "decisions.kvz": "0c3bcf88ecc827502930d43819baef45b97418b15f6d422610434bcff08137f7",
}

# Full v0.90 playground reports with only floating values normalised. A
# different libm can agree at common CDF inputs and still differ at others.
PORTABLE_GAUSSIAN = {
    "uncertainty.kvz": "19c262d8b7cd7373132073d974e60d77c8674500918907be04261346b9aa5f20",
    "worlds.kvz": "bd465f7138c0d9d62d916b952deeb5f140516a7a8607f2ce1e9adf4bbc455eda",
    "decisions.kvz": "c8b10a5d1982e5843007d339e00344a13c72eb264390bd5ef350e8f5d9d63494",
}


class SourceTests(unittest.TestCase):
    def test_previous_reports(self):
        for name, digest in BASELINE.items():
            with self.subTest(name=name):
                data = execute({"source":GALLERY["examples"][name]})
                encoded = json.dumps(data, sort_keys=True).encode()
                actual = hashlib.sha256(encoded).hexdigest()
                if name in PORTABLE_GAUSSIAN and actual not in (digest, LINUX_GAUSSIAN[name]):
                    self.assertEqual(report_digest(data), PORTABLE_GAUSSIAN[name])
                else:
                    self.assertIn(actual, (digest, LINUX_GAUSSIAN.get(name)))

    def test_format_equivalence(self):
        for name, program in GALLERY["examples"].items():
            with self.subTest(name=name):
                formatted = format_source(program)
                self.assertEqual(format_source(formatted), formatted)
                outputs = []
                for text in (program, formatted):
                    result = execute({"source":text})
                    result.pop("program_sha256")
                    outputs.append(result)
                self.assertEqual(*outputs)

    def test_quoted_markers(self):
        program = 'when 1 > 0 {\nreveal "a \\"#}\\" b" # }\n} otherwise {\nreveal "x"\n}'
        self.assertEqual(list(statements(program))[1], (2, 'reveal "a \\"#}\\" b"'))
        self.assertIn('\n    reveal "x"', format_source(program))
        self.assertEqual(execute({"source":program})["outputs"]["0"]["value"], 'a "#}" b')

    def test_comments_across_grammars(self):
        for name in ("demo.kvz","ask.kvz","worlds.kvz","chart.kvz","decisions.kvz"):
            original = GALLERY["examples"][name]
            commented = "\n".join(line+" # comment" for line in original.splitlines())
            a,b = [execute({"source":s}) for s in (original, commented)]
            for r in (a,b):
                r.pop("program_sha256")
            self.assertEqual(a,b)

    def test_diagnostics(self):
        for line, hint in [("dervie z = revenue","Did you mean derive"),
                           ("derive z = opened + 1","days_between"),
                           ("derive z = closed + 1","keep closed is present")]:
            with self.assertRaisesRegex(ValueError, "line 4: .*"+hint):
                execute({"source":'\n# title\ntake "tickets.csv"\n'+line,
                         "upload":{"name":"tickets.csv","content":"opened,closed\n2024-03-01,\n"}})

    def test_exact_math(self):
        src = 'take "sales.csv"\nderive z = -(0.10 + 0.20) / (+3)\nreveal'
        result = execute({"source":src})
        self.assertEqual(result["pipeline"]["rows"]["1"]["values"]["z"],"-1/10")

    def test_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"trial.kvz"
            cmd = [sys.executable, str(ROOT/"kivrenza.py"),str(path)]
            source = 'when 1 > 0 {\nreveal "hello"\n}\n'
            path.write_text(source)
            formatted = subprocess.check_output(cmd+["--format"], text=True)
            self.assertEqual(formatted, format_source(source))
            self.assertEqual(path.read_text(),source)
            checked = subprocess.check_output(cmd+["--check"], text=True)
            self.assertNotIn("hello",checked)
            path.write_text('take "missing.csv"\nreveal')
            self.assertNotEqual(subprocess.run(cmd+["--check"],capture_output=True).returncode,0)
            self.assertTrue(subprocess.check_output(cmd+["--format"]))
