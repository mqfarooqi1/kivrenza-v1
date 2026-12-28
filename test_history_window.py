from pathlib import Path
import json
import unittest
import kivrenza
from kivrenza_play import execute

CODE = Path("history_window.kvz").read_text()

class WindowTests(unittest.TestCase):
    def test_exact_origin(self):
        r = kivrenza.run_text(CODE)
        self.assertEqual([x["mean"] for x in r["outputs"].values()], ["15"])
        h = r["history"]["shifts[2]"]["origin"]
        self.assertEqual((h["position"], h["start"], h["end"], h["width"]), (2, 2, 4, 3))
        self.assertEqual([x["mean"] for x in h["inputs"]], ["120", "132", "165"])
        self.assertEqual(json.loads(json.dumps(r)), r)
        web = execute({"source": CODE})
        self.assertEqual(web["history"], r["history"])

    def test_omits_other_values(self):
        code = "s = [987654, 0.1, 0.2, 876543]\nshow s at 2\nexplain origin"
        report = kivrenza.run_text(code)
        raw = json.dumps(report)
        self.assertNotIn("987654", raw)
        self.assertNotIn("876543", raw)
        self.assertEqual(report["history"]["s[2]"]["origin"]["inputs"][0]["mean"], "1/10")

    def test_invalid_and_duplicate(self):
        for at in ("0", "-1", "3", "1.5", "x", "1000000000"):
            with self.subTest(at=at), self.assertRaisesRegex(ValueError, "F109"):
                kivrenza.run_text(f"s = [1,2]\nshow s at {at}")
        with self.assertRaisesRegex(ValueError, "F108"):
            kivrenza.run_text(CODE + "explain origin")

    def test_multiple_requests(self):
        code = "s = [1,2,3]\nshow s at 1\nexplain origin\nshow s at 3\nexplain origin"
        r = kivrenza.run_text(code)
        self.assertEqual(set(r["history"]), {"s[1]", "s[3]"})
        self.assertEqual([x["label"] for x in r["outputs"].values()], ["s[1]", "s[3]"])

    def test_unrecognised_module_extension(self):
        with self.assertRaisesRegex(ValueError, "expected a declaration"):
            kivrenza.run_text('import "module.txt"')
