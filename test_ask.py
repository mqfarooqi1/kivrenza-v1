from pathlib import Path
import json
import sqlite3
import unittest
import kivrenza

ROOT = Path(__file__).resolve().parent
ASK = (ROOT/"ask.kvz").read_text()


class AskTests(unittest.TestCase):
    def test_equivalence(self):
        result = kivrenza.run(ROOT/"ask.kvz")
        for stat, name in [("mean","demo"), ("median","median"), ("p90","p90")]:
            regular = kivrenza.run(ROOT/(name+".kvz"))
            answer = result["answers"][stat]
            for key in ("evidence_sha256", "minimum", "previous", "current", "outcome", "values"):
                self.assertEqual(answer[key],regular[key])

    def test_single_scan(self):
        class Once:
            called = False
            def __iter__(self):
                if self.called:
                    raise AssertionError("second scan")
                self.called=True
                return iter([(2026,0),(2026,0),(2026,100),(2025,20)])
        r=kivrenza.run_rows(ASK.split("try")[0],Once())
        self.assertTrue(r["disagreement"])
        self.assertIsNone(r["trial"])
        self.assertFalse(r["answers"]["mean"]["holds"])
        self.assertTrue(r["answers"]["median"]["holds"])

    def test_quotes(self):
        s='# question\nfrom "ignored.csv"\nask mean of cost by region\nis "South East" above West?'
        self.assertTrue(kivrenza.run_rows(s,[("South East",3),("West",2)])["answers"]["mean"]["holds"])

    def test_syntax(self):
        for s in [ASK.replace("median","mean"),ASK.replace("p90","p101"),
                  ASK.replace("below","less"),ASK.replace("try","test"),ASK+"extra\n"]:
            with self.assertRaisesRegex(ValueError,"Line"):
                kivrenza.run_text(s,base_dir=ROOT)

    def test_sql(self):
        db=sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        kivrenza.register_sqlite(db, ASK)
        out=json.loads(db.execute("WITH t(y,v) AS (VALUES(2026,1),(2025,2)) SELECT kivrenza_claim(y,v) FROM t").fetchone()[0])
        self.assertEqual(out["answers"]["mean"]["minimum"],1)
