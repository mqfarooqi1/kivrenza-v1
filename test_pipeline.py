import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from kivrenza import run
from kivrenza_play import execute

ROOT = Path(__file__).resolve().parent
SALES = (ROOT / "sales.kvz").read_text()


def query(body, csv="area,x\nA,2\nB,10\nA,4\n"):
    program = 'take "input.csv"\n' + body + "\nreveal"
    return execute({"source": program, "upload": {"name": "input.csv", "content": csv}})["pipeline"]


class PipelineTests(unittest.TestCase):
    def test_sales_trace(self):
        out = run(ROOT / "sales.kvz", workers=1)["pipeline"]
        self.assertEqual([s["after"] for s in out["stages"].values()], [6, 5, 5, 3, 3, 3])
        self.assertEqual([r["values"]["total"] for r in out["rows"].values()], ["1250", "1150", "620"])
        self.assertEqual(out["rows"]["1"]["source_rows"], "1, 4")

    def test_filter_order_and_fractions(self):
        out = query("keep x > 0\nderive ratio = 1 / x\nderive twice = ratio * 2\nkeep twice < 1",
                    "x\n0\n2\n3")
        self.assertEqual(out["rows"]["1"]["values"]["twice"], "2/3")
        self.assertEqual(out["rows"]["1"]["source_rows"], "3")

    def test_group_labels_and_exact_values(self):
        out = query("summarise by code {\n a = median(x)\n b = mean(x)\n c = min(x)\n d = max(x)\n}",
                    'code,x\n001,0.1\n001,0.2\n1,3\n"A,B",4')
        self.assertEqual(out["rows"]["1"]["values"],
                         dict(code="001", a="3/20", b="3/20", c="1/10", d="1/5"))
        self.assertEqual(out["rows"]["3"]["values"]["code"], "A,B")

    def test_numeric_rank_and_stable_ties(self):
        for direction, expected in [("ascending", ["2","3","1"]), ("descending", ["1","2","3"])]:
            rows = query("rank x "+direction, "x\n10\n2\n2")["rows"]
            self.assertEqual([r["source_rows"] for r in rows.values()], expected)

    def test_empty(self):
        table = query("keep x > 10\nsummarise by area {\n total = sum(x)\n}\nrank total descending")
        self.assertEqual(table["rows"], {})
        self.assertEqual(table["columns"], "area, total")

    def test_errors(self):
        for body, hint in [("keep x > 10\nderive z = y", "unknown name"),
                           ("keep area > 1", "row 1, column area"),
                           ("derive amount = 1 / (x - 10)", "row 2"),
                           ("derive x = 1", "duplicate"),
                           ("rank x descending\nkeep x > 1", "after rank"),
                           ("summarise by area {\n}", "at least one"),
                           ("summarise by area {\n a = sum(x)\n a = mean(x)\n}", "duplicate"),
                           ("keep x >= 2", "line 2"),
                           ("derive z = x.__class__", "line 2"),
                           ("reveal\nrank x ascending", "last")]:
            with self.subTest(body=body), self.assertRaisesRegex(ValueError, hint):
                query(body)
        with self.assertRaisesRegex(ValueError, "Did you mean revenue"):
            execute({"source": SALES.replace("revenue >", "revenu >")})

    def test_bad_inputs(self):
        for data in ["x,x\n1,2", "x\n1,2", "x\nNaN", "x\n" + "1\n"*10001]:
            with self.assertRaises(ValueError):
                query("keep x > 0", data)
        for source in ['take "../sales.csv"\nreveal', 'take "sales.csv"']:
            with self.assertRaises(ValueError):
                execute({"source": source})

    def test_verify_filtered_out_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)/"sales.csv"
            source = Path(tmp)/"sales.kvz"
            source.write_text(SALES)
            data.write_bytes((ROOT/data.name).read_bytes())
            saved = source.with_suffix(".json")
            saved.write_text(json.dumps(run(source, workers=1)))
            cmd = [sys.executable, str(ROOT/"kivrenza.py"), str(source), "--verify", str(saved)]
            subprocess.run(cmd, check=True, capture_output=True)
            data.write_bytes(data.read_bytes().replace(b"1000", b"999"))
            self.assertIn(b"Report mismatch", subprocess.run(cmd, capture_output=True).stderr)
