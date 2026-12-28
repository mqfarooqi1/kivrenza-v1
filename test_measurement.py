"""Bounded measurement error, partial information and missing observations."""
from fractions import Fraction as F
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Event
import unittest

from kvz_adaptive import solve_policy
from kvz_adaptive_verify import verify_policy
from kvz_capabilities import canonical, sha256
from kvz_integer_verify import OptimizationDenied
from measurement_audit import audit
from test_regions import run_map
from test_regret import split_feasibility, strict_edge


class MeasurementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        f = json.loads(Path(__file__).with_name("adaptive.example.json").read_bytes())
        cls.a, cls.p, _ = run_map(f)
        cls.base = dict(trusted_sha256=sha256(cls.a))
        cls.opts = dict(**cls.base, x_error=("1/10","1/20"))
        cls.raw = solve_policy(cls.a, cls.p, **cls.opts)

    def check(self, **kw):
        return verify_policy(self.raw, self.a, self.p, **self.opts, **kw)

    def test_exact_proof_compatibility(self):
        raw = solve_policy(self.a, self.p, **self.base)
        self.assertEqual(sha256(raw), "5ffc3f610c96417218a2c1848291127fb6ce593c67bbf2d298bac35f37f06eed")
        self.assertEqual(raw, solve_policy(self.a, self.p, x_error=("0","0.0"), **self.base))
        self.assertEqual(verify_policy(raw, self.a, self.p, **self.base)["schema"],
                         "kivrenza.adaptive-policy/1")

    def test_asymmetric_switch(self):
        r = self.check()["result"]
        self.assertEqual((r["observe"],r["worst_regret"],r["improvement"]), ("x","17/24","31/24"))
        self.assertEqual(r["alternatives"]["x"]["threshold"],"53/120")
        self.assertEqual(self.check(observation="53/120")["decision"]["side"],"left")
        self.assertEqual(self.check(observation="9/20")["decision"]["side"],"right")
        self.assertEqual(self.raw, solve_policy(self.a,self.p,**self.opts))

    def test_report_outside_true_domain(self):
        self.assertEqual(self.check(observation="-1/10")["decision"]["side"],"left")
        self.assertEqual(self.check(observation="21/20")["decision"]["side"],"right")
        for x in ("-101/1000","1051/1000"):
            with self.assertRaises(OptimizationDenied):
                self.check(observation=x)

    def test_interval_crosses_switch(self):
        d = self.check(interval=("x","2/5","1/2"))["decision"]
        self.assertEqual((d["status"],d["true_range"],d["values"]["b"],d["worst_regret"]),
                         ("conditional",["7/20","3/5"],1,"11/12"))
        d = self.check(interval=("x","-1/10","-1/10"))["decision"]
        self.assertEqual(d["true_range"],["0","0"])

    def test_missing_and_full_range(self):
        d = self.check(missing=True)["decision"]
        self.assertEqual(d["status"], "fallback")
        self.assertEqual(d["worst_regret"], "2")
        f = self.check(interval=("x","-1/10","21/20"))["decision"]
        self.assertEqual((f["values"], f["worst_regret"]), (d["values"], d["worst_regret"]))

    def test_overlap_removes_feasibility_but_partial_report_can_help(self):
        a, p, _ = run_map(split_feasibility())
        args = dict(trusted_sha256=sha256(a), x_error=("1/100","0"))
        raw = solve_policy(a,p,**args)
        checked = verify_policy(raw,a,p,missing=True,**args)
        self.assertEqual(checked["result"]["status"],"no_policy")
        self.assertEqual(checked["decision"]["status"],"abstain")
        uncertain = verify_policy(raw,a,p,interval=("x","49/100","51/100"),**args)["decision"]
        self.assertEqual(uncertain["status"], "abstain")
        self.assertNotIn("values", uncertain)
        narrow = verify_policy(raw,a,p,interval=("x","0","1/4"),**args)["decision"]
        self.assertEqual(narrow["values"]["a"], 1)

    def test_strict_endpoint(self):
        a, p, _ = run_map(strict_edge())
        for error, status in [(("0","0"),"adaptive"), (("0","1/1000"),"fixed")]:
            opts = dict(trusted_sha256=sha256(a), x_error=error)
            r = verify_policy(solve_policy(a,p,**opts),a,p,**opts)
            self.assertEqual(r["result"]["status"], status)

    def test_uninformative_and_negative_cut(self):
        args = dict(**self.base, x_error=("2","0"), axis="x")
        raw = solve_policy(self.a,self.p,**args)
        r = verify_policy(raw,self.a,self.p,**args)
        self.assertLess(F(r["cuts"]["x"]),0)
        self.assertEqual(r["result"]["status"], "fixed")
        with self.assertRaises(OptimizationDenied):
            verify_policy(raw,self.a,self.p,interval=("y","0","1"),**args)

    def test_errors_bound_to_caller(self):
        for options in [{},dict(x_error=("1/20","1/10")),dict(x_error=("1/10","1/20"),y_error=("0","1"))]:
            with self.assertRaises(OptimizationDenied):
                verify_policy(self.raw,self.a,self.p,**self.base,**options)
        for bad in [("-1/100","0"), ("0",), (True,False), ("0","1/0"), ("1",1)]:
            with self.assertRaises(OptimizationDenied):
                solve_policy(self.a,self.p,x_error=bad,**self.base)

    def test_corrupt_certificate(self):
        for edit in [lambda o:o["errors"].update(x=["0","0"]),
                     lambda o:o.update(schema="kivrenza.adaptive-policy/1"),
                     lambda o:o["cuts"].update(x="7/15"),
                     lambda o:o["cuts"].update(x="-0"),
                     lambda o:o["result"].update(worst_regret="1/3")]:
            obj = json.loads(self.raw)
            edit(obj)
            with self.assertRaises(OptimizationDenied):
                verify_policy(canonical(obj),self.a,self.p,**self.opts)

    def test_invalid_modes_and_intervals(self):
        for modes in [dict(missing=True,observation="0"), dict(missing=1),
                      dict(interval=("x","0","1"),observation="0"),
                      dict(interval=("","0","1")), dict(interval=("x","1","0")),
                      dict(interval=("x","-1","0")), dict(interval=("x","0","2"))]:
            with self.assertRaises(OptimizationDenied):
                self.check(**modes)
        stop = Event()
        stop.set()
        with self.assertRaises(OptimizationDenied):
            self.check(interval=("x","0","1"), cancel_event=stop)

    def test_audit(self):
        self.assertEqual(audit(), json.loads(Path(__file__).with_name("measurement_audit_results.json").read_bytes()))

    def test_cli(self):
        with tempfile.TemporaryDirectory() as d:
            a, p, out = [Path(d)/name for name in ("plan","map","proof")]
            a.write_bytes(self.a)
            p.write_bytes(self.p)
            options = ["--trust-sha256",sha256(self.a),"--x-error","1/10","1/20"]
            cmd = [sys.executable,"-B","-m"]
            subprocess.run([*cmd,"kvz_adaptive",a,p,*options,"--out",out],check=True,capture_output=True)
            self.assertEqual(out.read_bytes(), self.raw)
            for flags, expected in [(["--interval","x","2/5","1/2"],"conditional"),
                                    (["--missing"],"fallback")]:
                run = subprocess.run([*cmd,"kvz_adaptive_verify",a,p,out,*options,*flags],
                                     check=True,capture_output=True)
                self.assertEqual(json.loads(run.stdout)["decision"]["status"],expected)
