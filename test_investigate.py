import unittest
from fractions import Fraction as F
from pathlib import Path
from random import Random
import subprocess
import sys
import tempfile

from kivrenza_play import GALLERY, execute

SOURCE = GALLERY["examples"]["investigate.kvz"]
ROOT = Path(__file__).resolve().parent


def study(records=None, source=SOURCE):
    request = dict(source=source)
    if records is not None:
        data = "reminder,completed,history\n"+"".join(f"{a},{y},{h}\n" for a,y,h in records)
        request["upload"] = dict(name="reminders.csv",content=data)
    return execute(request)["pipeline"]["investigation"]


def direct(records):
    total = F()
    for group in set(r[2] for r in records):
        sample = [r for r in records if r[2]==group]
        for arm in (0,1):
            values = [y for a,y,h in sample if a==arm]
            if not values:
                return None
            total += (2*arm-1)*len(sample)*F(sum(values),len(values))
    return total/len(records)


class InvestigationTests(unittest.TestCase):
    def test_reversal(self):
        r = study()
        self.assertEqual((r["observed"],r["crude"],r["adjusted"]),("1/2","-1/5","1/4"))
        self.assertEqual((r["standardized0"],r["standardized1"]),("3/8","5/8"))
        self.assertTrue(r["reversal"])
        self.assertEqual(r["sensitivity"]["scenarios"]["5"],"1/5")
        self.assertIn("not verified", r["interpretation"])

    def test_single_deletions(self):
        rng = Random(25)
        for _ in range(40):
            data = [(a,rng.randrange(2),g) for g in range(3) for a in (0,1)
                    for i in range(rng.randint(1,5))]
            r = study(data)
            self.assertEqual(F(r["adjusted"]),direct(data))
            outcomes = [direct(data[:i]+data[i+1:]) for i in range(len(data))]
            usable = [v for v in outcomes if v is not None]
            d = r["sensitivity"]["deletions"]
            self.assertEqual(d["lost_overlap"], outcomes.count(None))
            if usable:
                self.assertEqual((F(d["minimum"]),F(d["maximum"])),(min(usable),max(usable)))

    def test_no_overlap(self):
        r = study([(1,1,"A"),(0,0,"B")])
        self.assertIsNone(r["adjusted"])
        self.assertEqual((r["lower"],r["upper"]),("0","1"))
        self.assertEqual(r["unsupported"],2)
        self.assertNotIn("sensitivity",r)

    def test_fragile(self):
        r = study([(1,1,"A"),(0,0,"A")])
        d = r["sensitivity"]["deletions"]
        self.assertEqual(d["lost_overlap"],2)
        self.assertIsNone(d["minimum"])

    def test_invalid(self):
        for data in [[], [(1,2,"a")],[(0,0," ")],[(2,1,"x")]]:
            with self.assertRaises(ValueError):
                study(data)
        for field in ["reminder","history, history","histori"]:
            with self.assertRaises(ValueError):
                study(source=SOURCE.replace("consider history","consider "+field))

    def test_verify(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder)/"investigate.kvz"
            p.write_text(SOURCE)
            data = p.with_name("reminders.csv")
            data.write_bytes((ROOT/data.name).read_bytes())
            cmd = [sys.executable,str(ROOT/"kivrenza.py"),str(p)]
            saved = p.with_suffix(".json")
            saved.write_bytes(subprocess.check_output(cmd+["--json"]))
            subprocess.run(cmd+["--verify",str(saved)],check=True,capture_output=True)
            data.write_bytes(data.read_bytes().replace(b"0,0,new",b"0,1,new",1))
            self.assertNotEqual(subprocess.run(cmd+["--verify",str(saved)],capture_output=True).returncode,0)
