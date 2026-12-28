from decimal import Decimal
from fractions import Fraction
import json
from pathlib import Path
from random import Random
import subprocess
import sys
import tempfile
import unittest

from kivrenza_play import execute, GALLERY

SOURCE = GALLERY["examples"]["simulate.kvz"]
ROOT = Path(__file__).resolve().parent


def run(program=SOURCE, data=None):
    request = {"source":program}
    if data is not None:
        request["upload"] = {"name":"sales.csv","content":"revenue,cost\n"+data}
    return execute(request)["pipeline"]


class SimulationTests(unittest.TestCase):
    def test_gallery(self):
        table = run()
        sim = table["simulation"]
        self.assertEqual((sim["original"],sim["scenario"],sim["delta"]), ("3520","4161","641"))
        self.assertEqual(sim["effects"], {"revenue":"930","cost":"-289"})
        self.assertEqual(sim["interaction"], "0")
        self.assertEqual(table["rows"]["1"]["values"]["profit"], "550")
        self.assertEqual(sim["rows"]["2"]["delta"], "150")

    def test_multiplicative_interaction(self):
        s = run(SOURCE.replace("revenue - cost","revenue * cost"),"10,20")["simulation"]
        self.assertEqual(s["effects"], {"revenue":"20","cost":"10"})
        self.assertEqual(s["interaction"], "1")
        self.assertEqual(s["delta"], "31")

    def test_decimal_oracle(self):
        rng = Random(22)
        for _ in range(30):
            data = [(Decimal(rng.randint(1,20000))/100,Decimal(rng.randint(0,5000))/100)
                    for _ in range(10)]
            src = SOURCE.replace("10%","12.5%").replace("rises 5%","falls 2.75%")
            sim = run(src,"\n".join(f"{a},{b}" for a,b in data))["simulation"]
            expected = sum(a*Decimal("1.125")-b*Decimal("0.9725") for a,b in data)
            self.assertEqual(Fraction(sim["scenario"]), Fraction(expected))
            self.assertEqual(sum(Fraction(r["delta"]) for r in sim["rows"].values()), Fraction(sim["delta"]))

    def test_fixed_cohort_and_dependencies(self):
        source = SOURCE.replace("simulate {","keep profit > 0\nderive doubled = profit * 2\nsimulate {")
        s = run(source.replace("rises 10%","falls 100%"),"1,2\n4,3")["simulation"]
        self.assertEqual(s["rows"], {"2":{"original":"2","scenario":"-63/10","delta":"-83/10"}})
        self.assertTrue(0 < s["scale"]["zero"] < 1)

    def test_contract(self):
        source = SOURCE.replace("derive profit", "expect {\n cost >= 0\n}\non failure {\n quarantine\n}\nderive profit")
        table = run(source,"10,-1\n20,4")
        self.assertEqual(table["contract"]["quarantined"],1)
        self.assertEqual(list(table["simulation"]["rows"]),["2"])

    def test_zero_and_negative(self):
        for data in ["1,1","1,2","0,0"]:
            self.assertIsNone(run(SOURCE,data)["simulation"]["percent"])

    def test_bad_inputs(self):
        for old,new in [("rises 10%","falls 101%"),("revenue rises","profit rises"),
                        ("cost rises","revenue rises"),("compare with original",""),
                        ("cost rises 5%","cost rises -1%"),("derive profit = revenue - cost",""),
                        ("visualise impact","visualise impact\nkeep revenue > 0"),
                        ("revenue - cost","revenue / cost")]:
            with self.subTest(change=new), self.assertRaises(ValueError):
                run(SOURCE.replace(old,new),"1,0")

    def test_verify(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)/"simulate.kvz"
            p.write_text(SOURCE)
            data = p.with_name("sales.csv")
            data.write_bytes((ROOT/"sales.csv").read_bytes())
            cmd = [sys.executable,str(ROOT/"kivrenza.py"),str(p)]
            report = p.with_suffix(".json")
            report.write_bytes(subprocess.check_output(cmd+["--json"]))
            self.assertEqual(json.loads(report.read_bytes())["pipeline"]["simulation"]["delta"], "641")
            subprocess.run(cmd+["--verify",str(report)],check=True,capture_output=True)
            self.assertEqual(data.read_bytes(),(ROOT/"sales.csv").read_bytes())
            p.write_text(SOURCE.replace("10%","11%"))
            self.assertNotEqual(subprocess.run(cmd+["--verify",str(report)],capture_output=True).returncode,0)
