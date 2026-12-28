import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from kivrenza_play import execute, GALLERY

ROOT = Path(__file__).resolve().parent
SOURCE = GALLERY["examples"]["quality.kvz"]
DATA = GALLERY["files"]["quality.csv"]


def run(source=SOURCE, data=DATA):
    return execute(dict(source=source, upload=dict(name="quality.csv", content=data)))["pipeline"]


class ContractTests(unittest.TestCase):
    def test_multiple_violations(self):
        result = run()
        audit = result["contract"]
        self.assertEqual((audit["checked"], audit["accepted"], audit["quarantined"], audit["violations"]),
                         (7, 3, 4, 7))
        self.assertEqual([row["source_rows"] for row in result["rows"].values()], ["1","6","7"])
        self.assertEqual(len(audit["rejected"]["3"]), 4)
        self.assertEqual(audit["rejected"]["2"]["4"], "duplicate")
        self.assertNotIn("sam@example.org", json.dumps(result))

    def test_contract_before_calculations(self):
        table = run(SOURCE.replace("reveal", "derive net = income / 2\nreveal"))
        self.assertEqual(sum(int(r["values"]["net"]) for r in table["rows"].values()), 47500)
        self.assertEqual(run(SOURCE.replace("income >= 0","income > 0"))["contract"]["accepted"], 2)

    def test_no_arbitrary_survivor(self):
        lines = DATA.splitlines()
        reverse = "\n".join([lines[0], *reversed(lines[1:])])
        for data in (DATA,reverse):
            keys = {r["values"]["customer_id"] for r in run(data=data)["rows"].values()}
            self.assertEqual(keys, {"001","005","006"})

    def test_blank_and_exact_text(self):
        data = "customer_id,age,email,income\n ,12,x,4\n1,1,x,1\n01,2,x,1\n"
        result = run(data=data)
        self.assertEqual(result["contract"]["accepted"], 2)
        self.assertEqual(result["contract"]["rejected"]["1"]["4"], "missing")

    def test_all_invalid_and_empty(self):
        for data in [DATA.splitlines()[0], DATA.splitlines()[0]+"\n7,2,,0"]:
            self.assertFalse(run(data=data)["rows"])

    def test_fail_closed(self):
        for src in [SOURCE.replace("quarantine",""), SOURCE.split("on failure")[0]+"reveal",
                    SOURCE.replace("quarantine", "skip"), SOURCE.replace("0 and 120","120 and 0"),
                    SOURCE.replace("email present","emial present"),SOURCE.replace("expect {","keep age > 0\nexpect {"),
                    SOURCE.replace("quarantine","quarantine\nquarantine"),SOURCE.replace("}\n\nreveal","reveal")]:
            with self.subTest(source=src), self.assertRaises(ValueError):
                run(src)

    def test_join_compatibility(self):
        source = GALLERY["examples"]["orders.kvz"].replace("derive profit",
            "expect {\n country present\n revenue >= 150\n}\non failure {\n quarantine\n}\nderive profit")
        result = run(source)
        self.assertEqual(result["contract"]["quarantined"],2)
        self.assertEqual(result["rows"]["2"]["lookup_rows"],"2")
        self.assertEqual(result["rows"]["2"]["source_rows"],"3")

    def test_cli_check_and_verification(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            program, data = folder/"quality.kvz", folder/"quality.csv"
            program.write_text(SOURCE)
            data.write_bytes(DATA.encode())
            args = [sys.executable, str(ROOT/"kivrenza.py"), str(program)]
            saved = folder/"report.json"
            saved.write_bytes(subprocess.check_output(args+["--json"]))
            subprocess.run(args+["--verify", str(saved)], check=True, capture_output=True)
            self.assertNotEqual(subprocess.run(args+["--check"], capture_output=True).returncode,0)
            self.assertEqual(data.read_bytes(), DATA.encode())
            data.write_text(DATA.replace("unknown","invalid"))
            self.assertNotEqual(subprocess.run(args+["--verify", str(saved)], capture_output=True).returncode,0)
            data.write_text("\n".join(DATA.splitlines()[:2]))
            subprocess.run(args+["--check"], check=True, capture_output=True)
