from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from kivrenza_play import execute, GALLERY

SOURCE = GALLERY["examples"]["forecast.kvz"]
DATA = GALLERY["files"]["monthly_sales.csv"]
ROOT = Path(__file__).resolve().parent


def series(values):
    return "month,revenue\n"+"".join(f"{2000+i//12}-{i%12+1:02},{x}\n" for i,x in enumerate(values))


def run(data=DATA, source=SOURCE):
    return execute(dict(source=source,upload=dict(name="monthly_sales.csv",content=data)))["pipeline"]["forecast"]


class ForecastTests(unittest.TestCase):
    def test_example(self):
        r = run()
        self.assertEqual(r["model"],"annual trend")
        self.assertEqual(r["origins"],19)
        self.assertFalse(r["capped"])
        self.assertIn("2022-05",r["flags"])
        self.assertEqual(list(r["future"])[-1],"2026-12")
        self.assertAlmostEqual(r["scores"]["annual trend"],18.020,places=3)

    def test_exact_fixtures(self):
        for fn in [lambda i:7, lambda i:100-3*i, lambda i:10*(i%12),
                   lambda i:i*4+(i%12)**2]:
            for horizon in (1,12,24):
                r = run(series([fn(i) for i in range(120)]),
                        SOURCE.replace("12 months",f"{horizon} months"))
                for i,p in enumerate(r["future"].values(),120):
                    self.assertAlmostEqual(p["estimate"],fn(i))
                    self.assertAlmostEqual(p["lower"],fn(i))
                    self.assertAlmostEqual(p["upper"],fn(i))

    def test_calibration_is_separate(self):
        changed = DATA.splitlines()
        changed[-1] = "2025-12,90000"
        a,b = run(),run("\n".join(changed))
        self.assertEqual(a["scores"],b["scores"])
        self.assertEqual(a["model"],b["model"])
        self.assertNotEqual(a["future"],b["future"])
        self.assertEqual(a["selection_end"],"2023-06")
        self.assertEqual(a["calibration_start"],"2023-07")

    def test_calibration_order_statistic(self):
        # The model selection window is constant. Last-value wins the tie.
        data = [0]*54+list(range(1,31))
        for pct in (50,80,95,99):
            r = run(series(data),SOURCE.replace("95%",str(pct)+"%"))
            self.assertEqual(r["model"],"last")
            self.assertEqual(r["capped"],pct==99)
            for h,p in enumerate(r["future"].values(),1):
                self.assertEqual((p["lower"],p["upper"]),(30-h,30+h))

    def test_distinct_widths(self):
        data = [0]*54+[i*i for i in range(1,31)]
        for pct in (50,80,95,99):
            r = run(series(data),SOURCE.replace("95%",str(pct)+"%"))
            k = min(19,(20*pct+99)//100)
            for h,p in enumerate(r["future"].values(),1):
                expected = (k-1+h)**2-(k-1)**2
                self.assertEqual(p["upper"]-p["estimate"],expected)

    def test_order_and_gaps(self):
        header,*rows = DATA.splitlines()
        self.assertEqual(run(),run("\n".join([header,*reversed(rows)])))
        for data in [DATA+rows[0],DATA.replace(rows[1]+"\n",""),
                     DATA.replace("2019-01","2019-13"),series(range(69)),
                     DATA.replace(rows[0],"2019-01,NA")]:
            with self.assertRaises(ValueError):
                run(data)

    def test_grammar(self):
        for old,new in [("12 months","25 months"),("12 months","0 months"),("95%","100%"),
                        ("95%","45%"),("over month","over revenue"),("over month","over typo")]:
            with self.assertRaises(ValueError):
                run(DATA,SOURCE.replace(old,new))

    def test_verify(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/"forecast.kvz"
            p.write_text(SOURCE)
            data = p.with_name("monthly_sales.csv")
            data.write_bytes(DATA.encode())
            cmd = [sys.executable,str(ROOT/"kivrenza.py"),str(p)]
            saved = p.with_suffix(".json")
            saved.write_bytes(subprocess.check_output(cmd+["--json"]))
            subprocess.run(cmd+["--verify",str(saved)],check=True,capture_output=True)
            p.write_text(SOURCE.replace("95%","90%"))
            self.assertNotEqual(subprocess.run(cmd+["--verify",str(saved)],capture_output=True).returncode,0)
