"""Checks for conditional stopping, strict boundaries and detached replay."""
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
from kvz_sequential import solve_sequential
from kvz_sequential_verify import verify_sequential
from sequential_audit import audit, covers
from test_precision import fixture
from test_regions import run_map
from test_regret import alternatives, split_feasibility, strict_edge


def build(family, target="0", **kw):
    a, p, _ = run_map(family)
    args = dict(trusted_sha256=sha256(a), max_regret=target, **kw)
    raw = solve_sequential(a,p,**args)

    def apply(**reports):
        return verify_sequential(raw,a,p,**args,**reports)
    return apply


class SequentialTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = fixture("adaptive")
        cls.a,cls.p,cls.info = run_map(cls.spec)
        cls.opts = dict(trusted_sha256=sha256(cls.a),max_regret="0")
        cls.raw = solve_sequential(cls.a,cls.p,**cls.opts)

    def check(self, **kw):
        return verify_sequential(self.raw,self.a,self.p,**dict(self.opts,**kw))

    def test_continuous_stop_regions(self):
        r = self.check()
        self.assertEqual(r["step"],dict(action="observe",axis="x",used={}))
        x = r["result"]["axes"]["x"]
        self.assertEqual(x["coverage"],"13/15")
        self.assertEqual(x["unresolved"],[dict(lower="2/5",upper="8/15",lower_closed=False,upper_closed=False)])
        self.assertEqual(r["result"]["axes"]["y"]["stop"],[])
        self.assertEqual(self.raw,solve_sequential(self.a,self.p,**self.opts))

    def test_two_readings_resolve_zero_regret(self):
        r = self.check(x="1/2")["step"]
        self.assertEqual(r["axis"],"y")
        self.assertTrue(r["remaining"]["complete"])
        for y, winner in [("0","b"),("1","a"),("3/4","b")]:
            d = self.check(x="1/2",y=y)["step"]
            self.assertEqual((d["values"][winner], d["worst_regret"]), (1,"0"))
            self.assertEqual(len(d["used"]),2)

    def test_endpoint_early_stop_ignores_second(self):
        for x, winner in [("2/5","a"),("8/15","b")]:
            d = self.check(x=x)["step"]
            self.assertEqual(d["values"][winner],1)
            self.assertEqual(d,self.check(x=x,y="1")["step"])
            self.assertEqual(d["used"],{"x":x})

    def test_noisy_second_can_require_abstention(self):
        check = build(self.spec,x_error=("1/100","1/100"))
        r = check(x="1/2")["step"]
        self.assertEqual(r["remaining"]["coverage"],"17/20")
        for y in ("27/40","33/40"):
            self.assertEqual(check(x="1/2",y=y)["step"]["action"],"decide")
        d = check(x="1/2",y="3/4")["step"]
        self.assertEqual(d["action"],"abstain")
        self.assertNotIn("values",d)

    def test_avoid_futile_second_measurement(self):
        check = build(split_feasibility(),target="1",x_error=("1/10","1/10"),first="x")
        self.assertEqual(check(x="1/2")["step"]["reason"],"second_reading_cannot_help")
        self.assertEqual(check(x="0")["step"]["action"],"decide")

    def test_fixed_needs_no_reading(self):
        r = build(self.spec,target="2")()
        self.assertTrue(r["result"]["fixed"])
        self.assertEqual(r["step"]["used"],{})
        self.assertEqual(r["step"]["worst_regret"],"2")

    def test_forced_order_and_input_bounds(self):
        check = build(self.spec,first="y")
        self.assertEqual(check()["step"]["axis"],"y")
        self.assertEqual(check(y="0")["step"]["axis"],"x")
        with self.assertRaises(OptimizationDenied):
            check(x="0")
        for kw in (dict(y="1/3"),dict(x="2"),dict(x=True),dict(x="0",y="-1")):
            with self.assertRaises(OptimizationDenied):
                self.check(**kw)

    def test_isolated_feasible_reading(self):
        f = split_feasibility()
        f["model"]["variables"][0]["effects"]["normal"]="0"
        f["model"]["variables"][1]["upper"]=0
        check = build(f)
        s = check()["result"]["axes"]["x"]
        self.assertEqual(s["coverage"],"0")
        self.assertTrue(covers(s["stop"],F(1,2)))
        self.assertEqual(check(x="1/2")["step"]["action"],"decide")
        self.assertEqual(check(x="499/1000")["step"]["action"],"abstain")

    def test_strict_feasibility_and_report_expansion(self):
        check = build(strict_edge())
        self.assertEqual(check(x="0")["step"]["values"]["a"],1)
        self.assertEqual(check(x="1/10000")["step"]["values"]["b"],1)
        noisy = build(strict_edge(),x_error=("1/10","0"))
        self.assertEqual(noisy(x="-1/10")["step"]["action"],"decide")
        self.assertEqual(noisy(x="0")["step"]["action"],"abstain")

    def test_no_feasible_state(self):
        f = alternatives()
        f["model"]["budget"]="0"
        self.assertEqual(build(f)()["step"]["reason"],"no_feasible_state")
        f["slopes"]["x"]["budget"]="1"
        self.assertEqual(build(f,upper=("1/2","1"))()["step"]["action"],"abstain")

    def test_restricted_box_and_degenerate_line(self):
        r = build(self.spec,lower=("0","1/2"),upper=("1","1/2"))()
        self.assertTrue(r["result"]["axes"]["x"]["complete"])
        self.assertEqual(r["result"]["first"],"x")
        self.assertEqual(build(self.spec,lower=("0","0"),upper=("0","0"))()["step"]["used"],{})

    def test_query_binding_and_corruption(self):
        for kw in (dict(max_regret="1"),dict(x_error=("0","1/9")),dict(lower=("1/2","0")),
                   dict(first="x"),dict(trusted_sha256="0"*64),dict(y_error=("1","-1"))):
            with self.assertRaises(OptimizationDenied):
                self.check(**kw)
        for mutate in [lambda r:r.update(first="y"), lambda r:r.update(fixed=0),
                       lambda r:r["axes"]["x"]["stop"].pop(),
                       lambda r:r["axes"]["x"]["stop"][0].update(upper_closed=False),
                       lambda r:r["axes"]["y"].update(coverage="1")]:
            obj = json.loads(self.raw)
            mutate(obj["result"])
            with self.assertRaises(OptimizationDenied):
                verify_sequential(canonical(obj),self.a,self.p,**self.opts)
        with self.assertRaises(OptimizationDenied):
            verify_sequential(self.raw,self.a,self.p+b" ",**self.opts)

    def test_resource_limits(self):
        stop = Event()
        stop.set()
        with self.assertRaises(OptimizationDenied):
            self.check(cancel_event=stop)
        with self.assertRaises(OptimizationDenied):
            solve_sequential(self.a,self.p,cancel_event=stop,**self.opts)
        f = fixture("adaptive")
        # The geometry search fits here but the independent replay does not.
        f["model"]["limits"]["max_nodes"] = self.info["summary"]["verification_work_records"]+300
        a,p,_ = run_map(f)
        with self.assertRaisesRegex(OptimizationDenied,"node_limit"):
            solve_sequential(a,p,trusted_sha256=sha256(a),max_regret="0")

    def test_audit(self):
        self.assertEqual(audit(), json.loads(Path(__file__).with_name("sequential_audit_results.json").read_bytes()))

    def test_detached_checker_and_cli(self):
        with tempfile.TemporaryDirectory() as d:
            a,p,out = [Path(d)/name for name in ("plan","map","proof")]
            a.write_bytes(self.a)
            p.write_bytes(self.p)
            flags = ["--trust-sha256",sha256(self.a),"--max-regret","0"]
            cmd = [sys.executable,"-B","-m","kvz_sequential",a,p,*flags,"--out",out]
            subprocess.run(cmd,check=True,capture_output=True)
            self.assertNotEqual(subprocess.run(cmd,capture_output=True).returncode,0)
            self.assertEqual(out.read_bytes(), self.raw)
            code = ("import kvz_sequential_verify as v,sys; "
                    "assert not {'kvz_sequential','kvz_precision','kvz_regions'}.intersection(sys.modules); v.main()")
            run = subprocess.run([sys.executable,"-B","-c",code,a,p,out,*flags,"--x","1/2"],
                                 check=True,capture_output=True)
            self.assertEqual(json.loads(run.stdout)["step"]["axis"],"y")
