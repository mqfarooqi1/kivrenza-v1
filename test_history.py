from pathlib import Path
import json
import unittest
import kivrenza

CODE = Path("history.kvz").read_text()
BASE = CODE.split("explain origin")[0]


class HistoryTests(unittest.TestCase):
    def test_origin_and_dependencies(self):
        r = kivrenza.run_text(CODE)
        self.assertEqual(r["outputs"], kivrenza.run_text(BASE)["outputs"])
        self.assertNotIn("history", kivrenza.run_text(BASE))
        info = r["history"]["shifts"]
        self.assertEqual([s["series"] for s in info["dependencies"]], ["sales","rates","shifts"])
        self.assertEqual([s["line"] for s in info["dependencies"]], [8,9,11])
        self.assertEqual([s["count"] for s in info["dependencies"]], [4,3,2])
        self.assertEqual(info["origin"]["width"], 3)
        self.assertEqual([x["mean"] for x in info["origin"]["inputs"]], ["100","120","132","165"])
        self.assertEqual(json.loads(json.dumps(r)), r)

    def test_selective_disclosure(self):
        code = "private = [987654,2]\na = [3,4]\nshow a\n"
        r = kivrenza.run_text(code+"trace dependencies")
        self.assertNotIn("987654", json.dumps(r))
        self.assertNotIn("origin", r["history"]["a"])
        r = kivrenza.run_text(code+"explain origin")
        self.assertNotIn("dependencies", r["history"]["a"])
        self.assertEqual(r["history"]["a"]["origin"]["width"], 1)

    def test_exact_windows(self):
        for depth in range(5):
            code = "define diff from x to y\n    return y - x\ns0 = [0.1, 0.2, 0.3, 0.4, 0.5]\n"
            for i in range(depth):
                code += f"s{i+1} = diff across s{i}\n"
            code += f"show s{depth}\ntrace dependencies\nexplain origin"
            r = kivrenza.run_text(code)
            h = r["history"][f"s{depth}"]
            self.assertEqual(len(h["dependencies"]), depth+1)
            self.assertEqual(h["origin"]["width"], depth+1)
            self.assertEqual(len(r["outputs"]), 5-depth)
            self.assertEqual(h["origin"]["inputs"][0]["mean"], "1/10")

    def test_bad_placement(self):
        for code, error in [("trace dependencies","F107"), (CODE+"explain origin","F108"),
                            ("let a = 5\nexplain origin","F107")]:
            with self.assertRaisesRegex(ValueError, error):
                kivrenza.run_text(code)
