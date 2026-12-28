"""Continuous threshold search, certificate integrity and observed decisions."""
from copy import deepcopy
from fractions import Fraction as F
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Event
import unittest

from adaptive_audit import audit, evaluate
from kvz_adaptive import solve_policy
from kvz_adaptive_verify import verify_policy
from kvz_capabilities import canonical, sha256
from kvz_integer_verify import OptimizationDenied
from test_regions import run_map
from test_regret import alternatives, split_feasibility, strict_edge


class AdaptiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = json.loads(Path(__file__).with_name("adaptive.example.json").read_bytes())
        cls.a, cls.p, cls.info = run_map(cls.spec)
        cls.opts = dict(trusted_sha256=sha256(cls.a))
        cls.raw = solve_policy(cls.a, cls.p, **cls.opts)

    def verify(self, raw, **kw):
        return verify_policy(raw, self.a, self.p, **self.opts, **kw)

    def test_cut_inside_slab(self):
        r = self.verify(self.raw)["result"]
        self.assertEqual((r["observe"], r["worst_regret"], r["improvement"]), ("x","1/3","5/3"))
        self.assertEqual(r["alternatives"]["x"]["threshold"], "7/15")
        self.assertNotIn("7/15", {v[0] for c in self.info["cells"] for v in c["vertices"]})
        self.assertEqual(self.raw, solve_policy(self.a, self.p, **self.opts))

    def test_dispatch_and_bounds(self):
        for x, side in [("0","left"), ("7/15","left"), ("466667/1000000","right"), ("1","right")]:
            d = self.verify(self.raw, observation=x)["decision"]
            self.assertEqual(d["side"], side)
            self.assertEqual(d["values"]["b"], int(side == "right"))
        with self.assertRaises(OptimizationDenied):
            self.verify(self.raw, observation="1001/1000")

    def test_no_value_in_uninformative_observation(self):
        r = evaluate(self.spec)
        self.assertEqual(r["alternatives"]["y"]["worst_regret"], "2")
        raw = solve_policy(self.a, self.p, axis="y", **self.opts)
        self.assertEqual(self.verify(raw, axis="y")["result"]["status"], "fixed")
        with self.assertRaises(OptimizationDenied):
            self.verify(raw, axis="y", observation="0")

    def test_feasibility_restored(self):
        r = evaluate(split_feasibility())
        self.assertIsNone(r["fixed"])
        self.assertIsNone(r["improvement"])
        self.assertIsNone(r["alternatives"]["y"])
        self.assertEqual((r["observe"], r["worst_regret"]), ("x","0"))

    def test_no_axis_suffices_despite_feasibility(self):
        f = split_feasibility()
        slopes = f["slopes"]["y"]["scenarios"]
        for s, slope in zip(f["model"]["scenarios"], ("-1","1")):
            s.update(floor="0", baseline="0")
            slopes[s["id"]]["baseline"] = slope
        self.assertEqual(run_map(f)[2]["summary"]["infeasible_cells"], 0)
        self.assertEqual(evaluate(f)["status"], "no_policy")

    def test_strict_boundary_both_directions(self):
        f = strict_edge()
        rule = evaluate(f)["alternatives"]["x"]
        self.assertEqual((rule["threshold"],rule["equal_to"],rule["worst_regret"]), ("0","left","0"))
        for s in f["model"]["scenarios"]:
            slope = f["slopes"]["x"]["scenarios"][s["id"]]
            s["baseline"] = str(F(s["baseline"])+F(slope["baseline"]))
            slope["baseline"] = str(-F(slope["baseline"]))
        rule = evaluate(f)["alternatives"]["x"]
        self.assertEqual((rule["threshold"],rule["equal_to"],rule["worst_regret"]), ("1","right","0"))

    def test_subbox_and_singleton(self):
        r = evaluate(self.spec, ("1/4","1/4"), ("3/4","3/4"))
        self.assertEqual(r["worst_regret"], "1/6")
        self.assertEqual(evaluate(self.spec, ("1/2","1"), ("1/2","1"))["status"], "fixed")
        self.assertEqual(evaluate(self.spec, ("0","0"), ("1","0"))["worst_regret"], "0")

    def test_empty_frontier(self):
        f = alternatives()
        f["model"]["budget"] = "0"
        self.assertEqual(evaluate(f)["status"], "no_policy")

    def test_proof_tampering(self):
        for mutate in [
            lambda c: c.update(regions_sha256="0"*64),
            lambda c: c["result"].update(improvement="2"),
            lambda c: c["result"].update(observe="y"),
            lambda c: c["cuts"].pop("y"),
            lambda c: c["cuts"].update(x="14/30"),
            lambda c: c["cuts"].update(x=False),
            lambda c: c["result"]["alternatives"]["x"].update(equal_to="right"),
            lambda c: c["result"]["alternatives"]["x"]["left"].update(a=True),
        ]:
            obj = json.loads(self.raw)
            mutate(obj)
            with self.assertRaises(OptimizationDenied):
                self.verify(canonical(obj))

    def test_suboptimal_cuts_fail_lower_bound(self):
        for t in ("0","1/3","1/2","1"):
            obj = json.loads(self.raw)
            obj["cuts"]["x"] = t
            with self.assertRaisesRegex(OptimizationDenied, "unproved_policy_bound"):
                self.verify(canonical(obj))

    def test_binding_and_cancel(self):
        for args in [dict(axis="x"),dict(lower=("1/10","0")),dict(axis="z"),dict(upper=("2","1"))]:
            with self.assertRaises(OptimizationDenied):
                self.verify(self.raw, **args)
        with self.assertRaises(OptimizationDenied):
            verify_policy(self.raw, self.a, self.p+b" ", **self.opts)
        stop = Event()
        stop.set()
        with self.assertRaises(OptimizationDenied):
            self.verify(self.raw, cancel_event=stop)
        with self.assertRaises(OptimizationDenied):
            solve_policy(self.a, self.p, cancel_event=stop, **self.opts)

    def test_budget_enforced(self):
        f = deepcopy(self.spec)
        f["model"]["limits"]["max_nodes"] = self.info["summary"]["verification_work_records"] + 500
        a, p, _ = run_map(f)
        with self.assertRaisesRegex(OptimizationDenied, "node_limit"):
            solve_policy(a, p, trusted_sha256=sha256(a))

    def test_audit_replay(self):
        expected = json.loads(Path(__file__).with_name("adaptive_audit_results.json").read_bytes())
        self.assertEqual(audit(), expected)

    def test_cli_detached_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            a, p, out = [Path(d)/name for name in ("plan","map","proof")]
            a.write_bytes(self.a)
            p.write_bytes(self.p)
            trust = ["--trust-sha256",sha256(self.a)]
            cmd = [sys.executable,"-B","-m","kvz_adaptive",a,p,*trust,"--out",out]
            subprocess.run(cmd, capture_output=True, check=True)
            self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
            self.assertEqual(out.read_bytes(), self.raw)
            code = ("import kvz_adaptive_verify as v,sys; "
                    "assert not {'kvz_adaptive','kvz_regret','kvz_regions'}.intersection(sys.modules); v.main()")
            run = subprocess.run([sys.executable,"-B","-c",code,a,p,out,*trust,"--observe","3/4"],
                                 capture_output=True, check=True)
            self.assertEqual(json.loads(run.stdout)["decision"]["values"], {"a":0,"b":1})
