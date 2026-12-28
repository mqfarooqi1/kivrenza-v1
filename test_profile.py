import json
from pathlib import Path
from random import Random
from statistics import correlation
import subprocess
import sys
import tempfile
import unittest

from kivrenza_play import GALLERY, execute

SOURCE = GALLERY["examples"]["profile.kvz"]
DATA = GALLERY["files"]["activity.csv"]
ROOT = Path(__file__).resolve().parent


def profile(data=DATA,source=SOURCE):
    return execute(dict(source=source,upload=dict(name="activity.csv",content=data)))["pipeline"]["profile"]


class ProfileTests(unittest.TestCase):
    def test_gallery(self):
        p = profile()
        self.assertEqual(p["duplicates"],dict(extra=1,examples={"12":3}))
        self.assertEqual(p["fields"]["channel"]["missing_rows"],"5")
        self.assertEqual(p["fields"]["month"]["examples"],"2025-05")
        self.assertEqual(p["fields"]["account_id"]["repeated_rows"],"3, 12")
        self.assertEqual(p["quality"]["completeness"],59/60)
        pair = p["pairs"]["0"]
        self.assertTrue(pair["reversal"])
        self.assertEqual(pair["excluded_rows"],"11")
        self.assertEqual(pair["without_flags"],1)
        self.assertAlmostEqual(pair["correlation"],-.34262298324707074)

    def test_mixed(self):
        p = profile("code,empty,amount,date\n001, ,NA,2024-02-29\n002,,0,2023-02-29")
        self.assertEqual(p["fields"]["code"]["kind"],"identifier")
        self.assertEqual(p["fields"]["empty"]["kind"],"empty")
        self.assertEqual(p["fields"]["amount"]["kind"],"mixed")
        self.assertEqual(p["fields"]["date"]["invalid_dates"],"2")
        self.assertEqual(p["quality"]["blank"],2)

    def test_bounded_calendar(self):
        p = profile("date\n0001-01-01\n9999-12-31")
        self.assertEqual(len(p["fields"]["date"]["examples"].split(", ")),10)
        self.assertEqual(profile("date\n2024-02-28\n2024-03-01")["fields"]["date"]["examples"],"2024-02-29")

    def test_filtered_rows(self):
        report = execute(dict(source=SOURCE.replace("understand data","keep visits < 500\nunderstand data")))
        self.assertNotIn("rows", report["pipeline"])
        p = report["pipeline"]["profile"]
        self.assertEqual(p["duplicates"]["examples"],{"12":3})
        self.assertFalse(p["pairs"]["0"]["reversal"])
        self.assertNotIn("Store",json.dumps(p))

    def test_complete_pairs(self):
        for data in ["a,b\n1,2\n2,3\n3,4","a,b\n1,2\n1,3\n1,4\n1,5"]:
            self.assertIsNone(profile(data)["pairs"]["0"]["correlation"])
        p = profile("a,b\n1,2\n2,4\n3,6\n4,8\n,100\n99,")
        self.assertEqual(p["pairs"]["0"]["count"],4)
        self.assertEqual(p["pairs"]["0"]["correlation"],1)

    def test_reference(self):
        rng = Random(29)
        for _ in range(50):
            a = [rng.randrange(-100,101) for _ in range(30)]
            b = [rng.randrange(-100,101) for _ in range(30)]
            data = "x,y\n"+"".join(f"{x},{y}\n" for x,y in zip(a,b))
            self.assertAlmostEqual(profile(data)["pairs"]["0"]["correlation"],correlation(a,b),places=12)

    def test_checks(self):
        subset = 'take "activity.csv"\nunderstand data {\n detect missing\n}'
        p = profile(source=subset)
        for k in ("quality","pairs","duplicates","suggestions"):
            self.assertNotIn(k,p)
        for instruction in ("detect misssing","","detect missing\ndetect missing"):
            with self.assertRaises(ValueError):
                profile(source=subset.replace("detect missing",instruction))
        with self.assertRaisesRegex(ValueError,"12 numeric"):
            profile(",".join("f"+str(i) for i in range(13))+"\n"+",".join(["1"]*13))

    def test_cli_and_verify(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/"profile.kvz"
            p.write_text(SOURCE)
            data = p.with_name("activity.csv")
            data.write_bytes(DATA.encode())
            cmd = [sys.executable,str(ROOT/"kivrenza.py"),str(p)]
            self.assertIn("Outliers: 1 | rows 11",subprocess.check_output(cmd,text=True))
            saved = p.with_suffix(".json")
            saved.write_bytes(subprocess.check_output(cmd+["--json"]))
            subprocess.run(cmd+["--verify",str(saved)],check=True,capture_output=True)
            self.assertEqual(data.read_bytes(),DATA.encode())
            data.write_text(DATA.replace("Web","App"))
            self.assertNotEqual(subprocess.run(cmd+["--verify",str(saved)],capture_output=True).returncode,0)
