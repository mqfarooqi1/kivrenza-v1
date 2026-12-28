"""Exact sensor limits, open endpoints, independent proof and CLI checks."""
from fractions import Fraction as F
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Event
import unittest

from kvz_capabilities import canonical, sha256
from kvz_integer_verify import OptimizationDenied
from kvz_precision import solve_precision
from kvz_precision_verify import verify_precision
from precision_audit import audit
from test_regions import run_map
from test_regret import alternatives, split_feasibility


def fixture(name):
    return json.loads(Path(__file__).with_name(name+".example.json").read_bytes())


def checked(spec, target="1", scale=None, **kw):
    a, p, _ = run_map(spec)
    args = dict(trusted_sha256=sha256(a), max_regret=target, **kw)
    raw = solve_precision(a, p, **args)
    return verify_precision(raw, a, p, check_scale=scale, **args)


class PrecisionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a, cls.p, _ = run_map(fixture("adaptive"))
        cls.args = dict(trusted_sha256=sha256(cls.a), max_regret="1")
        cls.raw = solve_precision(cls.a, cls.p, **cls.args)

    def verify(self, raw, **kw):
        return verify_precision(raw, self.a, self.p, **dict(self.args, **kw))

    def test_maximum(self):
        r = self.verify(self.raw)
        self.assertEqual((r["result"]["status"], r["result"]["axis"], r["result"]["scale"]),
                         ("maximum","x","2/15"))
        self.assertEqual(r["policy"]["threshold"],"7/15")
        self.assertTrue(r["policy"]["accepted"])
        self.assertEqual(self.raw, solve_precision(self.a,self.p,**self.args))

    def test_rejection_explains_incompatible_thresholds(self):
        self.assertTrue(self.verify(self.raw, check_scale="2/15")["policy"]["accepted"])
        d = self.verify(self.raw, check_scale="4003/30000")["policy"]
        self.assertFalse(d["accepted"])
        self.assertGreater(F(d["required_at_least"]), F(d["required_at_most"]))
        self.assertNotIn("threshold",d)

    def test_asymmetric_weights(self):
        d = checked(fixture("adaptive"),weights=("2","1"))["policy"]
        self.assertEqual((d["scale"], d["threshold"], d["errors"]), ("4/45","19/45",["8/45","4/45"]))
        d = checked(fixture("adaptive"),weights=("0","1"),scale="1/10")["policy"]
        self.assertEqual(d["errors"],["0","1/10"])
        self.assertEqual(d["threshold"],"31/60")

    def test_open_limit_and_interior_witness(self):
        f = fixture("precision_open")
        r = checked(f)
        self.assertEqual((r["result"]["status"], r["result"]["scale"]), ("supremum","1/4"))
        self.assertEqual(r["policy"]["scale"],"1/8")
        self.assertTrue(checked(f,scale="249999/1000000")["policy"]["accepted"])
        self.assertEqual(checked(f,scale="1/4")["policy"]["reason"],"excluded_endpoint")

    def test_only_right_can_own_tie(self):
        f = fixture("precision_open")
        f["model"]["scenarios"][0].update(require_positive=False, floor="0")
        d = checked(f)["policy"]
        self.assertEqual((d["scale"],d["threshold"],d["equal_to"]), ("1/4","1/2","right"))

    def test_zero_limit(self):
        f = split_feasibility()
        r = checked(f)
        self.assertEqual((r["result"]["status"],r["result"]["scale"]), ("maximum","0"))
        self.assertFalse(checked(f,scale="1/1000000000")["policy"]["accepted"])

    def test_impossible(self):
        self.assertEqual(checked(fixture("adaptive"),target="1/4")["result"]["status"],"impossible")
        self.assertFalse(checked(fixture("adaptive"),axis="y")["policy"]["accepted"])
        f = alternatives()
        f["model"]["budget"] = "0"
        self.assertEqual(checked(f)["result"]["reason"],"empty_frontier")

    def test_fixed_and_degenerate_domains(self):
        f = fixture("adaptive")
        r = checked(f, target="2", scale="10000")
        self.assertEqual(r["result"]["status"], "unbounded")
        self.assertEqual(r["policy"]["fixed"],r["result"]["fixed"])
        self.assertEqual(checked(f,lower=("1/2","1"),upper=("1/2","1"),target="0")["result"]["status"],
                         "unbounded")
        self.assertEqual(checked(f,upper=("1","0"))["result"]["scale"],"1/5")

    def test_invalid_inputs_and_cancellation(self):
        for kw in [dict(max_regret="-1"), dict(weights=("0","0")), dict(weights=("1","-1")),
                   dict(axis="z"), dict(check_scale="-1"), dict(max_regret="1/0")]:
            with self.assertRaises(OptimizationDenied):
                self.verify(self.raw,**kw)
        stop = Event()
        stop.set()
        with self.assertRaises(OptimizationDenied):
            solve_precision(self.a,self.p,cancel_event=stop,**self.args)
        with self.assertRaises(OptimizationDenied):
            self.verify(self.raw,cancel_event=stop)

    def test_query_binding(self):
        for kw in [dict(max_regret="2"),dict(weights=("2","1")),dict(lower=("1/9","0")),dict(axis="x"),
                   dict(trusted_sha256="0"*64)]:
            with self.assertRaises(OptimizationDenied):
                self.verify(self.raw, **kw)
        with self.assertRaises(OptimizationDenied):
            verify_precision(self.raw,self.a,self.p+b" ",**self.args)

    def test_forged_evidence(self):
        for change in [
            lambda obj: obj["result"].update(scale="1"),
            lambda obj: obj["evidence"].pop("y"),
            lambda obj: obj["evidence"]["x"]["left"]["blocks"].pop(),
            lambda obj: obj["evidence"]["x"]["left"]["blocks"][0].update(cell=False),
            lambda obj: obj["evidence"]["x"]["left"]["blocks"][1].update(point=["0","0"]),
            lambda obj: obj["evidence"]["x"]["left"].update(limit="1/2"),
            lambda obj: obj["evidence"]["x"]["left"].update(limit="2/3"),
            lambda obj: obj["evidence"]["x"]["right"].update(limit="2/6"),
            lambda obj: obj["result"]["alternatives"]["x"]["left"].update(a=True),
        ]:
            obj = json.loads(self.raw)
            change(obj)
            with self.assertRaises(OptimizationDenied):
                self.verify(canonical(obj))

    def test_constraint_witness_tampering(self):
        a,p,_ = run_map(split_feasibility())
        args = dict(trusted_sha256=sha256(a),max_regret="10")
        obj = json.loads(solve_precision(a,p,**args))
        # A constant zero budget slack cannot violate a non-strict budget.
        obj["evidence"]["x"]["left"]["blocks"][0]["requirement"] = 0
        with self.assertRaisesRegex(OptimizationDenied,"false_precision_constraint"):
            verify_precision(canonical(obj),a,p,**args)

    def test_budget_applies_to_search(self):
        f = fixture("adaptive")
        _, _, info = run_map(f)
        f["model"]["limits"]["max_nodes"] = info["summary"]["verification_work_records"] + 500
        a,p,_ = run_map(f)
        with self.assertRaisesRegex(OptimizationDenied, "node_limit"):
            solve_precision(a,p,trusted_sha256=sha256(a),max_regret="1")

    def test_audit_replay(self):
        expected = json.loads(Path(__file__).with_name("precision_audit_results.json").read_bytes())
        self.assertEqual(audit(), expected)

    def test_cli_and_detached_checker(self):
        with tempfile.TemporaryDirectory() as d:
            a,p,out = [Path(d)/name for name in ("plan","map","proof")]
            a.write_bytes(self.a)
            p.write_bytes(self.p)
            flags = ["--trust-sha256",sha256(self.a),"--max-regret","1"]
            cmd = [sys.executable,"-B","-m","kvz_precision",a,p,*flags,"--out",out]
            subprocess.run(cmd,check=True,capture_output=True)
            self.assertNotEqual(subprocess.run(cmd,capture_output=True).returncode,0)
            self.assertEqual(out.read_bytes(), self.raw)
            code = ("import kvz_precision_verify as v,sys; "
                    "assert not {'kvz_precision','kvz_adaptive','kvz_regions'}.intersection(sys.modules); v.main()")
            run = subprocess.run([sys.executable,"-B","-c",code,a,p,out,*flags,"--check-scale","1/7"],
                                 check=True,capture_output=True)
            r = json.loads(run.stdout)
            self.assertTrue(r["verified"])
            self.assertFalse(r["policy"]["accepted"])
