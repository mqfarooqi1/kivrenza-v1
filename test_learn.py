import json
from math import exp
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from kivrenza_play import GALLERY, execute
from kvz_learn import _partition, predict

SOURCE = GALLERY["examples"]["learn.kvz"]
DATA = GALLERY["files"]["churn.csv"]
ROOT = Path(__file__).resolve().parent


def learn(source=SOURCE, data=DATA):
    return execute(dict(source=source,upload=dict(name="churn.csv",content=data)))["pipeline"]["learning"]


class LearningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = learn()

    def test_holdout_isolation(self):
        header,*records = DATA.splitlines()
        for key in self.result["predictions"]:
            i = int(key)-1
            records[i] = records[i][:-1]+str(1-int(records[i][-1]))
        changed = learn(data="\n".join([header,*records]))
        for key in ("model","selected","validation_brier","split"):
            self.assertEqual(changed[key],self.result[key])
        self.assertNotEqual(changed["test_brier"],self.result["test_brier"])
        self.assertAlmostEqual(changed["accuracy"]+self.result["accuracy"],1)

    def test_validation_isolation(self):
        header,*records = DATA.splitlines()
        for i,row in enumerate(records):
            if _partition(list(map(float,row.split(",")[:-1])))=="validation":
                records[i] = row[:-1]+str(1-int(row[-1]))
        changed = learn(data="\n".join([header,*records]))
        self.assertNotEqual(changed["validation_brier"],self.result["validation_brier"])
        self.assertEqual(changed["selected"],"baseline")
        self.assertEqual(changed["test_brier"],self.result["baseline_brier"])

    def test_independent_replay(self):
        r = self.result
        self.assertEqual(r["selected"],"logistic")
        self.assertEqual(sum(r["split"].values()),600)
        rows = DATA.splitlines()
        errors, correct = [],0
        for idx,p in r["predictions"].items():
            a,t,s,y = map(int,rows[int(idx)].split(","))
            v = predict(r["model"],dict(age=a,tenure=t,spending=s))
            self.assertAlmostEqual(v,1/(1+exp(-r["model"]["intercept"]-sum(p["log_odds"].values()))))
            self.assertEqual(v,p["probability"])
            errors.append((v-y)**2)
            correct += int((v>=0.5)==y)
        self.assertEqual(correct,97)
        self.assertAlmostEqual(sum(errors)/len(errors),r["test_brier"])
        self.assertEqual(sum(c["count"] for c in r["calibration"].values()),len(errors))
        self.assertEqual(sum(r["confusion"].values()),len(errors))
        self.assertGreater(r["importance"]["tenure"],r["importance"]["age"])

    def test_duplicate_vectors(self):
        key = next(iter(self.result["predictions"]))
        new = learn(data=DATA+DATA.splitlines()[int(key)]+"\n")
        self.assertIn("601",new["predictions"])
        self.assertEqual(new["model"],self.result["model"])

    def test_stump(self):
        data = "z,x,churn\n"+"".join(f"{i},{i%2},{int(i>150)}\n" for i in range(300))
        r = learn(SOURCE.replace("age, tenure, spending","z, x"),data)
        self.assertEqual(r["selected"],"stump")
        self.assertEqual(r["model"]["field"],"z")

    def test_rejections(self):
        for source in [SOURCE.replace("age,","churn,"),SOURCE.replace("age,","tenure,"),
                       SOURCE.replace("validate automatically",""),SOURCE.replace("age,","agge,"),
                       SOURCE.replace("learn churn","derive proxy = churn * 2\nlearn churn").replace("age,","proxy,")]:
            with self.assertRaises(ValueError):
                learn(source)
        for data in ["age,tenure,spending,churn\n1,2,3,1\n", DATA.replace(",0\n",",2\n",1)]:
            with self.assertRaises(ValueError):
                learn(data=data)
        for invert in (0,1):
            data = "x,label,churn\n"+"".join(f"{i},{i%2 ^ invert},{i%2}\n" for i in range(300))
            with self.assertRaisesRegex(ValueError,"leakage"):
                learn(SOURCE.replace("age, tenure, spending","x, label"),data)

    def test_verification(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)/"learn.kvz"
            p.write_text(SOURCE)
            p.with_name("churn.csv").write_bytes(DATA.encode())
            cmd = [sys.executable,str(ROOT/"kivrenza.py"),str(p)]
            saved = p.with_suffix(".json")
            saved.write_bytes(subprocess.check_output(cmd+["--json"]))
            subprocess.run(cmd+["--verify",str(saved)],check=True,capture_output=True)
            report = json.loads(saved.read_bytes())
            report["pipeline"]["learning"]["accuracy"] = 1
            saved.write_text(json.dumps(report))
            self.assertNotEqual(subprocess.run(cmd+["--verify",str(saved)],capture_output=True).returncode,0)
