import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import kivrenza
from kivrenza_provenance_verify import Replay, seal, verify, digest

ROOT = Path(__file__).resolve().parent
CODE = (ROOT / "expression_history.kvz").read_text()


class ProvenanceTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.program = self.root / "sample.kvz"
        self.program.write_text(CODE, encoding="utf8")

    def export(self, text=None):
        if text is not None:
            self.program.write_text(text, encoding="utf8")
        return kivrenza.export_provenance(self.program)

    def test_exact_window(self):
        blob = self.export()
        self.assertEqual(blob, self.export())
        payload = verify(blob, self.program, digest(self.program.read_bytes()))
        claim = payload["claims"]["changes[2]"]
        self.assertEqual([x["position"] for x in claim["inputs"]], [2, 3])
        self.assertEqual([x["coefficients"] for x in claim["inputs"]], [{"base": "4"}]*2)
        self.assertEqual(claim["outputs"], [{"position": 2, "mean": "10", "coefficients": {}}])
        self.assertNotIn(b"987654", blob)
        self.assertNotIn(b"unrelated", blob)
        self.assertNotIn(b'"sd"', blob)

    def test_resealed_tampering(self):
        blob = self.export()
        for alter in (
            lambda p: p["claims"]["changes[2]"]["outputs"][0].update(mean="11"),
            lambda p: p["claims"]["changes[2]"]["inputs"][0]["coefficients"].update(base="5"),
            lambda p: p["claims"]["changes[2]"]["scalars"].pop(),
            lambda p: p["claims"]["changes[2]"]["functions"][0].update(return_line=100),
            lambda p: p["claims"].clear(),
            lambda p: p.update(extra=True),
        ):
            with self.subTest(alter=alter):
                payload = json.loads(blob)
                del payload["evidence_sha256"]
                alter(payload)
                with self.assertRaisesRegex(ValueError, "mismatch"):
                    verify(seal(payload), self.program)

    def test_source_hash_and_canonical_bytes(self):
        blob = self.export()
        with self.assertRaisesRegex(ValueError, "trusted program"):
            verify(blob, self.program, "0"*64)
        with self.assertRaisesRegex(ValueError, "mismatch"):
            verify(blob + b" ", self.program)
        self.program.write_text(CODE + "# same calculation, different source\n")
        with self.assertRaisesRegex(ValueError, "mismatch"):
            verify(blob, self.program)

    def test_nested_module_guard_rational_and_hash(self):
        (self.root/"a.kvz").write_text('import "b.kvz"\ndefine ratio(a,b) {\nrequire b > 0\nreturn divide(a,b)\n}\n')
        (self.root/"b.kvz").write_text("define divide(a,b) {\nreturn a/b\n}\n")
        blob = self.export('import "a.kvz"\nlet n = 1\ns = [ratio(n,3),2]\nshow s\ntrace expressions\n')
        p = verify(blob, self.program)
        self.assertEqual(set(p["module_sha256"]), {"a.kvz","b.kvz"})
        self.assertEqual(p["claims"]["s"]["outputs"][0]["mean"], "1/3")
        self.assertEqual([x["source"] for x in p["claims"]["s"]["functions"]], ["b.kvz","a.kvz"])
        (self.root/"b.kvz").write_text("define divide(a,b) {\nreturn a/b\n}\n# modified")
        with self.assertRaisesRegex(ValueError, "mismatch"):
            verify(blob, self.program)

    def test_chained_and_full_outputs(self):
        blob = self.export("""define delta from a to b
    return b-a
x : uncertain = 10 +/- 0.25
s = [x, x+1, x+3, x+6]
t = delta across s
u = delta across t
show u
trace dependencies
trace expressions
show s at 1
trace expressions
""")
        p = verify(blob, self.program)
        self.assertEqual([v["mean"] for v in p["claims"]["u"]["outputs"]], ["1","1"])
        self.assertEqual(p["claims"]["s[1]"]["outputs"][0]["coefficients"], {"x":"1/4"})

    def test_fail_closed(self):
        for code in (
            'import "../outside.kvz"\n',
            's = [1,2]\nshow s\n',
            's = [1,2]\nshow s\ntrace expressions\nreveal 1\n',
            's = [1,2]\nshow s\ntrace expressions\ntrace expressions\n',
            's = [__import__("os"),2]\nshow s\ntrace expressions\n',
            's = [1**2,2]\nshow s\ntrace expressions\n',
            's = [1,2]\nshow s at 0\ntrace expressions\n',
            's = [1,2]\nshow s\ntrace expressions\nlet x = 1/0\n',
        ):
            with self.subTest(code=code):
                with patch.object(kivrenza, "run", side_effect=AssertionError("must not run")):
                    with self.assertRaises(ValueError):
                        self.export(code)

    def test_interpreter_disagreement_is_not_exported(self):
        actual = kivrenza.run(self.program)
        actual["outputs"]["0"]["mean"] = "999"
        with patch.object(kivrenza, "run", return_value=actual):
            with self.assertRaisesRegex(ValueError, "mismatch"):
                self.export()

    def test_standalone_cli_and_no_overwrite(self):
        evidence = self.root/"sample.json"
        evidence.write_bytes(self.export())
        checker = self.root/"verify.py"
        shutil.copyfile(ROOT/"kivrenza_provenance_verify.py", checker)
        result = subprocess.run([sys.executable, "-I", str(checker), str(evidence), "--program", str(self.program)],
                                cwd=self.root, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Verified 1", result.stdout)
        before = evidence.read_bytes()
        result = subprocess.run([sys.executable, str(ROOT/"kivrenza.py"), str(self.program), "--provenance", str(evidence)],
                                capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(evidence.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
