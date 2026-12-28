"""Resource guard: exact results commit only after successful completion."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch

from kivrenza import run
from kvz_budget import metered, charge, current_meter, WorkLimit
from kvz_guard import guarded_run, SOURCE_LIMIT, SCHEMA, _valid_worker_outcome


class GuardTests(unittest.TestCase):
    def assertNoReport(self, outcome, status, reason):
        self.assertEqual(outcome["schema"], SCHEMA)
        self.assertEqual((outcome["status"],outcome["reason"]),(status,reason))
        self.assertNotIn("report",outcome)
        self.assertIn("elapsed_ms",outcome)

    def test_exact_completion_and_boundary(self):
        normal = run("ask.kvz")
        unlimited = guarded_run("ask.kvz", max_work=10000)
        self.assertEqual(unlimited["report"], normal)
        ledger = unlimited["work"]
        self.assertEqual(ledger["used"],sum(ledger["by_kind"].values()))
        self.assertEqual(ledger["by_kind"]["observations"],6)
        self.assertEqual(ledger["by_kind"]["measures"],3)
        exact = guarded_run("ask.kvz", max_work=ledger["used"])
        self.assertEqual(exact["report"],normal)
        self.assertEqual(exact["work"]["by_kind"],ledger["by_kind"])
        short = guarded_run("ask.kvz", max_work=ledger["used"]-1)
        self.assertNoReport(short,"interrupted","work_limit")
        self.assertLessEqual(short["work"]["used"],short["work"]["limit"])
        self.assertGreater(short["work"]["used"]+short["next_charge"]["units"],
                           short["work"]["limit"])
        again = guarded_run("ask.kvz",max_work=ledger["used"]-1)
        self.assertEqual((short["work"],short["next_charge"]),(again["work"],again["next_charge"]))

    def test_zero_and_skipped_rows(self):
        with TemporaryDirectory() as d:
            p=Path(d)/"check.kvz"
            p.write_text('from "data.csv"\nask mean of days by year\nis 2026 below 2025?\n')
            (p.parent/"data.csv").write_text("year,days\n2027,3\n2026,1\n2025,2\n")
            zero=guarded_run(p,max_work=0)
            self.assertNoReport(zero,"interrupted","work_limit")
            self.assertEqual(zero["next_charge"],dict(kind="observations",units=1))
            result=guarded_run(p,max_work=1000)
            self.assertEqual(result["work"]["by_kind"]["observations"],3)
            self.assertEqual(result["report"],run(p))

    def test_subgroups_and_large_virtual_trial(self):
        for name in ("within.kvz","explore.kvz","demo.kvz"):
            out=guarded_run(name,max_work=100000)
            self.assertEqual(out["report"],run(name))
            if name != "demo.kvz":
                self.assertGreater(out["work"]["by_kind"]["subgroups"],0)
                self.assertGreater(out["work"]["by_kind"]["partition_updates"],0)
        with TemporaryDirectory() as d:
            root=Path(d)
            p=root/"large.kvz"
            p.write_text('from "data.csv"\nask median, p90 of days by year\nis 2026 below 2025?\ntry up to 1000000000000 more at 100\n')
            (root/"data.csv").write_text("year,days\n2026,0\n2026,1\n2025,30\n2025,31\n")
            result=guarded_run(p,max_work=1000)
            self.assertEqual(result["report"],run(p))
            self.assertLess(result["work"]["by_kind"]["search_evaluations"],200)

    def test_unsupported_work_is_explicit_but_timeout_only_runs(self):
        for name in ("worlds.kvz","reversal.kvz","sales.kvz","expression_history.kvz","paired.kvz"):
            result=guarded_run(name,max_work=100000)
            self.assertNoReport(result,"rejected","unsupported_work_meter")
            self.assertEqual(result["work"]["used"],0)
            out=guarded_run(name)
            self.assertEqual(out["report"],run(name,workers=1))
            self.assertIsNone(out["work"])

    def test_size_limits(self):
        normal=run("ask.kvz")
        size=len(json.dumps(normal,ensure_ascii=True,separators=(",",":")).encode())
        result=guarded_run("ask.kvz",max_report_bytes=size)
        self.assertEqual(result["report"],normal)
        self.assertNoReport(guarded_run("ask.kvz",max_report_bytes=size-1),
                            "interrupted","report_limit")
        with TemporaryDirectory() as d:
            p=Path(d)/"large.kvz"
            p.write_bytes(b"#"*(SOURCE_LIMIT+1))
            self.assertNoReport(guarded_run(p),"rejected","source_limit")

    def test_active_deadline_reaps_real_child(self):
        # A controlled sleeping child exercises the actual OS kill/reap path.
        real_popen=subprocess.Popen
        children=[]
        def slow(*args,**kwargs):
            child=real_popen([sys.executable,"-c","import time; time.sleep(60)"],**kwargs)
            children.append(child)
            return child
        with patch("kvz_guard.subprocess.Popen",side_effect=slow):
            outcome=guarded_run("ask.kvz",timeout_ms=300)
        self.assertNoReport(outcome,"interrupted","deadline")
        self.assertEqual(len(children),1)
        self.assertIsNotNone(children[0].poll())

    def test_cancel_before_and_during_execution(self):
        event=threading.Event()
        event.set()
        with patch("kvz_guard.subprocess.Popen") as spawn:
            self.assertNoReport(guarded_run("ask.kvz",cancel_event=event),"interrupted","cancelled")
            spawn.assert_not_called()
        event.clear()
        real_popen=subprocess.Popen
        children=[]
        def slow(*args,**kwargs):
            child=real_popen([sys.executable,"-c","import time; time.sleep(60)"],**kwargs)
            children.append(child)
            event.set()
            return child
        with patch("kvz_guard.subprocess.Popen",side_effect=slow):
            out=guarded_run("ask.kvz",cancel_event=event)
        self.assertNoReport(out,"interrupted","cancelled")
        self.assertIsNotNone(children[0].poll())

    def test_worker_failure_and_malformed_protocol(self):
        out=guarded_run("missing-file-does-not-exist.kvz")
        self.assertNoReport(out,"failed","program_error")
        real_popen=subprocess.Popen
        for code, reason in ((7,"worker_exit"),(0,"invalid_worker_response")):
            def fail(*args,**kwargs):
                return real_popen([sys.executable,"-c",f"raise SystemExit({code})"],**kwargs)
            with patch("kvz_guard.subprocess.Popen",side_effect=fail):
                self.assertNoReport(guarded_run("ask.kvz"),"failed",reason)

    def test_meter_isolation_and_batch_reservation(self):
        with metered(3) as m:
            charge("a",2)
            with self.assertRaises(ValueError):
                charge("a",-1)
            with self.assertRaises(WorkLimit):
                charge("b",2)
            self.assertEqual(m.snapshot(),dict(limit=3,used=2,by_kind={"a":2}))
            with metered(1):
                charge("a")
            self.assertIs(current_meter(),m)
        self.assertIsNone(current_meter())

    def test_protocol_rejects_contradictory_results(self):
        out=guarded_run("ask.kvz",max_work=1000)
        limits=out["limits"]
        self.assertTrue(_valid_worker_outcome(out,limits))
        for bad in (dict(out,status="interrupted",reason="work_limit"),
                    dict(out,reason="deadline"),dict(out,work=None),
                    dict(out,work=dict(out["work"],used=0)),
                    dict(out,next_charge={"kind":"measures","units":1})):
            self.assertFalse(_valid_worker_outcome(bad,limits))

    def test_validation_and_cli(self):
        for kwargs in (dict(timeout_ms=0),dict(max_work=-1),dict(max_work=True),
                       dict(max_report_bytes=0),dict(timeout_ms=1.5)):
            with self.assertRaises(ValueError):
                guarded_run("ask.kvz",**kwargs)
        cmd=[sys.executable,"-B","kivrenza.py","ask.kvz"]
        for flags, code in ((["--guarded","--max-work","500"],0),
                            (["--guarded","--max-work","0"],3),
                            (["--max-work","500"],2),
                            (["--guarded","--workers","2"],2),
                            (["--guarded","--portable-evidence","never-write.json"],2)):
            proc=subprocess.run(cmd+flags,capture_output=True,text=True)
            self.assertEqual(proc.returncode,code,proc.stderr)
            if code in (0,3):
                self.assertEqual(json.loads(proc.stdout)["schema"],SCHEMA)
        self.assertFalse(Path("never-write.json").exists())


if __name__=="__main__":
    unittest.main()
