import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from kivrenza_play import GALLERY, execute
from kvz_learn import _split

DATA = GALLERY["files"]["renewals.csv"]
TIME = GALLERY["examples"]["later.kvz"]
GROUP = GALLERY["examples"]["groups.kvz"]
GAP = TIME.replace("over month", "over month\n    gap 1 period")


def run(source, data=DATA):
    return execute(dict(source=source,upload=dict(name="renewals.csv",content=data)))["pipeline"]["learning"]


def mutate(choose):
    header,*lines = DATA.splitlines()
    for i,line in enumerate(lines):
        if choose(i+1,line.split(",")[1]):
            lines[i] = line[:-1]+str(1-int(line[-1]))
    return "\n".join([header,*lines])


class ValidationTests(unittest.TestCase):
    def test_disjoint_groups(self):
        rows = [({"key":f" person{i%53} "},[i]) for i in range(420)]
        assigned,audit = _split(rows,"by","key",0)
        self.assertEqual(assigned,_split(rows[::-1],"by","key",0)[0])
        self.assertEqual(set(assigned.values()),{"train","validation","test"})
        self.assertEqual(len(assigned),420)
        for i in range(53):
            self.assertEqual(len({assigned[j] for j in range(i,420,53)}),1)
        self.assertEqual(audit["units"],53)

    def test_held_out_customers(self):
        r = run(GROUP)
        lines = DATA.splitlines()
        test = {int(i) for i in r["predictions"]}
        ids = {lines[i].split(",")[0] for i in test}
        self.assertEqual(len(ids),16)
        self.assertEqual(len(test),192)
        self.assertTrue(all((line.split(",")[0] in ids)==(i in test)
                            for i,line in enumerate(lines[1:],1)))

    def test_timeline(self):
        header,*lines = DATA.splitlines()
        r = run(TIME,"\n".join([header,*lines[::-1]]))
        a = r["validation"]
        self.assertLess(a["blocks"]["train"]["last"],a["blocks"]["validation"]["first"])
        self.assertLess(a["blocks"]["validation"]["last"],a["blocks"]["test"]["first"])
        self.assertEqual(r["split"],dict(train=560,validation=160,test=240))
        stats = a["periods"]
        self.assertEqual(stats["2025-12"]["observed"],.25)
        self.assertAlmostEqual(sum(x["count"]*x["brier"] for x in stats.values())/240,r["test_brier"])

    def test_gap_isolation(self):
        r = run(GAP)
        self.assertEqual(r["validation"]["excluded"],160)
        self.assertEqual(r["validation"]["excluded_periods"],"2025-07, 2025-09")
        self.assertEqual(r,run(GAP,mutate(lambda i,m:m in ("2025-07","2025-09"))))

    def test_test_labels_do_not_train_or_select(self):
        for src in (GROUP,TIME):
            r = run(src)
            changed = run(src,mutate(lambda i,m:str(i) in r["predictions"]))
            for key in ("model","selected","validation_brier","split"):
                self.assertEqual(r[key],changed[key])
            self.assertNotEqual(r["accuracy"],changed["accuracy"])

    def test_invalid_keys_and_dates(self):
        for key in ("2025-13","2025-02-29","2025-02-01",""):
            with self.subTest(key=key), self.assertRaises(ValueError):
                run(TIME,DATA.replace("2025-01",key,1))
        for src in (GROUP.replace("usage,","customer_id,"),TIME.replace("over month","by renewed"),
                    GAP.replace("1 period","2 periods"),GAP.replace("over month","by customer_id"),
                    GROUP.replace("by customer_id","by typo"),
                    TIME.replace("learn renewed","derive alias = renewed + 1\nlearn renewed").replace("over month","by alias"),
                    GROUP.replace("learn renewed","derive alias = trim(customer_id)\nlearn renewed").replace("usage,","alias,")):
            with self.assertRaises(ValueError):
                run(src)

    def test_dates_and_ties(self):
        rows = [({"d":f"2024-02-{i:02}"},[2*i+j]) for i in range(20,30) for j in (0,1)]
        assignments,_ = _split(rows,"over","d",0)
        self.assertEqual(assignments[58],"test")
        self.assertTrue(all(assignments[2*i]==assignments[2*i+1] for i in range(20,30)))

    def test_automatic_still_supported(self):
        r = run(TIME.replace("over month","automatically"))
        self.assertNotIn("validation",r)
        self.assertEqual(r["split"],dict(train=580,validation=186,test=194))

    def test_verify(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)/"later.kvz"
            p.write_text(TIME)
            p.with_name("renewals.csv").write_bytes(DATA.encode())
            cmd = [sys.executable,str(Path(__file__).resolve().parent/"kivrenza.py"),str(p)]
            saved = p.with_suffix(".json")
            saved.write_bytes(subprocess.check_output(cmd+["--json"]))
            subprocess.run(cmd+["--verify",str(saved)],check=True,capture_output=True)
            p.write_text(GAP)
            self.assertNotEqual(subprocess.run(cmd+["--verify",str(saved)],capture_output=True).returncode,0)
