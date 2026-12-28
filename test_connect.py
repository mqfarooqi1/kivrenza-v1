import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from kivrenza import run
from kivrenza_play import execute, GALLERY

PROGRAM = GALLERY["examples"]["orders.kvz"]
ROOT = Path(__file__).resolve().parent


def check(content, name="customers.csv", source=PROGRAM):
    return execute({"source": source, "upload": {"name": name, "content": content}})["pipeline"]


class ConnectTests(unittest.TestCase):
    def test_totals_and_alignment(self):
        table = run(ROOT/"orders.kvz", workers=1)["pipeline"]
        self.assertEqual(table["connection"]["unused_rows"], "4")
        self.assertEqual(table["connection"]["matched"], 4)
        self.assertEqual(table["rows"]["1"], dict(values=dict(country="Australia", total="180"),
                         source_rows="1, 3, 4", lookup_rows="2, 2, 3"))
        self.assertEqual(sum(int(r["values"]["total"]) for r in table["rows"].values()), 330)

    def test_duplicates_even_if_unused(self):
        for key in ["001", "004"]:
            with self.assertRaisesRegex(ValueError, "duplicate customer_id"):
                check(GALLERY["files"]["customers.csv"] + key + ",Europe\n")

    def test_exact_ids(self):
        with self.assertRaisesRegex(ValueError, "2 unmatched rows.*1, 3"):
            check(GALLERY["files"]["customers.csv"].replace("001", "1"))

    def test_blank_either_side(self):
        for name in ["customers.csv", "orders.csv"]:
            with self.assertRaisesRegex(ValueError, "blank customer_id"):
                check(GALLERY["files"][name].replace("001", ""), name)

    def test_schema(self):
        with self.assertRaisesRegex(ValueError, "overlapping column"):
            check("customer_id,cost\n001,3")
        with self.assertRaisesRegex(ValueError, "missing key column"):
            check("id,country\n001,A")

    def test_contract(self):
        for source in [PROGRAM.replace("expect many to one", ""),
                       PROGRAM.replace("many to one", "many to many"),
                       PROGRAM.replace("connect", "keep revenue > 0\nconnect"),
                       PROGRAM.replace("customers.csv", "../customers.csv")]:
            with self.assertRaises(ValueError):
                execute({"source":source})

    def test_filter_trace(self):
        source = PROGRAM.replace("derive profit", "keep revenue > 150\nderive profit")
        rows = execute({"source":source})["pipeline"]["rows"]
        self.assertEqual(rows["2"]["source_rows"], "3")
        self.assertEqual(rows["2"]["lookup_rows"], "2")

    def test_unused_lookup_changes_verification(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for name in ("orders.csv","orders.kvz","customers.csv"):
                (folder/name).write_bytes((ROOT/name).read_bytes())
            program = folder/"orders.kvz"
            report = folder/"report.json"
            report.write_text(json.dumps(run(program, workers=1)))
            cmd = [sys.executable, str(ROOT/"kivrenza.py"), str(program), "--verify", str(report)]
            subprocess.run(cmd, check=True, capture_output=True)
            lookup = folder/"customers.csv"
            lookup.write_bytes(lookup.read_bytes().replace(b"Japan", b"France"))
            self.assertIn(b"Report mismatch", subprocess.run(cmd, capture_output=True).stderr)
