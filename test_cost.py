"""Costs, frequency shifts, replay safety and exact mixed-order optimisation."""
from fractions import Fraction as F
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Event
import unittest

from cost_audit import audit, enumerate_costs
from kvz_capabilities import canonical, sha256
from kvz_cost import optimal_share, solve_cost
from kvz_cost_verify import certify, verify_cost
from kvz_integer_verify import OptimizationDenied
from test_precision import fixture
from test_regions import run_map
from test_regret import split_feasibility


class CostTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a,cls.p,cls.info = run_map(fixture("cost"))
        cls.w = Path(__file__).with_name("workload.example.json").read_bytes()
        cls.args = dict(trusted_sha256=sha256(cls.a),max_regret="0",mode="mixed")
        cls.raw = solve_cost(cls.a,cls.p,cls.w,**cls.args)

    def check(self, **kw):
        return verify_cost(self.raw,self.a,self.p,self.w,**dict(self.args,**kw))

    def test_best_single_order(self):
        opts = dict(self.args,mode="single")
        raw = solve_cost(self.a,self.p,self.w,**opts)
        d = verify_cost(raw,self.a,self.p,self.w,**opts)
        self.assertEqual((d["result"]["worst_mean_cost"],d["step"]["axis"]),("47/10","y"))
        self.assertEqual(d["result"]["worst_profiles"],["morning"])

    def test_mix_improves_worst_profile(self):
        r = self.check()
        self.assertEqual(r["step"],dict(action="route",tickets=5,x_tickets=3,spent="0"))
        self.assertEqual(r["result"]["improvement"],"9/10")
        self.assertEqual(r["result"]["worst_profiles"],["evening","morning"])
        for profile in r["result"]["profiles"].values():
            self.assertEqual((profile["mean_cost"],profile["decided"]),("19/5",10))
        self.assertEqual(self.raw,solve_cost(self.a,self.p,self.w,**self.args))

    def test_ticket_and_charges(self):
        for t in range(5):
            axis = "x" if t<3 else "y"
            self.assertEqual(self.check(ticket=t)["step"]["axis"],axis)
        d = self.check(ticket=2,x="1/4",y="1")["step"]
        self.assertEqual((d["spent"],d["used"]),("3",dict(x="1/4")))
        d = self.check(ticket=3,y="1")["step"]
        self.assertEqual((d["axis"],d["spent"],d["next_cost"]),("x","2","3"))
        d = self.check(ticket=3,y="1",x="1/4")["step"]
        self.assertEqual((d["spent"],d["worst_regret"]),("5","0"))

    def test_draw_before_observing(self):
        chosen = self.check(draw=True)["step"]
        self.assertEqual(chosen,self.check(ticket=chosen["ticket"])["step"])
        for kw in [dict(draw=True,x="0"),dict(ticket=0,draw=True),dict(ticket=True),
                   dict(x="0"),dict(ticket=-1),dict(ticket=5),dict(ticket=0,y="0"),
                   dict(ticket=0,x="0",y="2")]:
            with self.assertRaises(OptimizationDenied):
                self.check(**kw)

    def test_unseen_report_still_checked(self):
        d = self.check(ticket=1,x="7/8",y="7/8")["step"]
        self.assertEqual((d["values"]["b"],d["worst_regret"]),(1,"0"))
        self.assertEqual(d["spent"],"5")

    def test_only_frequencies_change(self):
        w = json.loads(self.w)
        for profile, axis in [("morning","x"),("evening","y")]:
            data = canonical(dict(w,profiles={profile:w["profiles"][profile]}))
            raw = solve_cost(self.a,self.p,data,**self.args)
            r = verify_cost(raw,self.a,self.p,data,**self.args)
            self.assertEqual(r["step"]["axis"],axis)

    def test_equal_costs_and_fixed(self):
        data = json.loads(self.w)
        data["costs"] = dict(x="0",y="0")
        r = json.loads(solve_cost(self.a,self.p,canonical(data),**self.args))["result"]
        self.assertEqual((r["x_share"],r["worst_mean_cost"]),("0","0"))
        opts = dict(self.args,max_regret="2")
        raw = solve_cost(self.a,self.p,self.w,**opts)
        checked = verify_cost(raw,self.a,self.p,self.w,**opts)
        self.assertIsNone(checked["result"]["best_single"])
        self.assertEqual((checked["step"]["spent"],checked["step"]["used"]),("0",{}))

    def test_futile_second_reading_is_not_billed(self):
        a,p,_ = run_map(split_feasibility())
        w = json.loads(self.w)
        w["profiles"] = dict(uncertain=[dict(x="1/2",y="1/2",count=7)])
        data = canonical(w)
        opts = dict(trusted_sha256=sha256(a),max_regret="1",x_error=("1/10","1/10"))
        raw = solve_cost(a,p,data,**opts)
        d = verify_cost(raw,a,p,data,x="1/2",y="1/2",**opts)
        self.assertEqual(d["result"]["profiles"]["uncertain"]["abstained"],7)
        self.assertEqual((d["step"]["action"],d["step"]["spent"]),("abstain","3"))

    def test_duplicate_rows_are_aggregated(self):
        w = json.loads(self.w)
        rows = w["profiles"]["morning"]
        rows[0]["count"] = 5
        rows.append(dict(rows[0],count=4))
        raw = solve_cost(self.a,self.p,canonical(w),**self.args)
        self.assertEqual(json.loads(raw)["result"],self.check()["result"])

    def test_invalid_data(self):
        for change in [lambda w:w.update(profiles={}), lambda w:w["costs"].update(x="-1"),
                       lambda w:w["profiles"].update(bad=[]),lambda w:w.update(extra="bad"),
                       lambda w:w["profiles"]["morning"][0].update(count=True),
                       lambda w:w["profiles"]["morning"][0].update(count=0),
                       lambda w:w["profiles"]["morning"][0].update(x="2"),
                       lambda w:w["profiles"]["morning"][0].update(y=0.5)]:
            w = json.loads(self.w)
            change(w)
            with self.assertRaises(OptimizationDenied):
                solve_cost(self.a,self.p,canonical(w),**self.args)
        for raw in (b"{}", b'{"schema":1,"schema":2}', b"not json"):
            with self.assertRaises(OptimizationDenied):
                solve_cost(self.a,self.p,raw,**self.args)

    def test_certificate_and_query_binding(self):
        for kw in [dict(mode="single"),dict(x_error=("0","1/20")),dict(max_regret="1"),
                   dict(trusted_sha256="0"*64),dict(lower=("0","1/2"))]:
            with self.assertRaises(OptimizationDenied):
                self.check(**kw)
        with self.assertRaises(OptimizationDenied):
            verify_cost(self.raw,self.a,self.p,self.w+b" ",**self.args)
        for change in [lambda r:r.update(x_share="1/2"),lambda r:r.update(worst_mean_cost="0"),
                       lambda r:r.update(x_share="6/10"),lambda r:r["profiles"].pop("evening"),
                       lambda r:r["profiles"]["morning"].update(abstained=True)]:
            obj = json.loads(self.raw)
            change(obj["result"])
            with self.assertRaises(OptimizationDenied):
                verify_cost(canonical(obj),self.a,self.p,self.w,**self.args)

    def test_plateau_and_parallel_lines(self):
        # The upper envelope has a minimum across [1/3,2/3].
        profiles = [(F(x),F(y)) for x,y in ((0,3),(2,2),(3,0),(1,1),(2,2))]
        lines = {str(i):(y,x-y) for i,(x,y) in enumerate(profiles)}
        stats = {k:dict(orders={"x":dict(first_readings=1)}) for k in lines}
        expected = enumerate_costs(profiles)
        self.assertEqual(expected,(2,F(1,3)))
        self.assertEqual(optimal_share(lines,"mixed"),expected[1])
        with self.assertRaises(OptimizationDenied):
            certify(stats,lines,"mixed",F(1,2))

    def test_cancellation_and_budget(self):
        stop = Event()
        stop.set()
        with self.assertRaises(OptimizationDenied):
            self.check(cancel_event=stop)
        with self.assertRaises(OptimizationDenied):
            solve_cost(self.a,self.p,self.w,cancel_event=stop,**self.args)
        w = json.loads(self.w)
        w["profiles"]["morning"] *= 600
        f = fixture("cost")
        f["model"]["limits"]["max_nodes"] = self.info["summary"]["verification_work_records"]+1000
        a,p,_ = run_map(f)
        with self.assertRaisesRegex(OptimizationDenied,"node_limit"):
            solve_cost(a,p,canonical(w),trusted_sha256=sha256(a),max_regret="0")

    def test_audit(self):
        self.assertEqual(audit(),json.loads(Path(__file__).with_name("cost_audit_results.json").read_bytes()))

    def test_detached_cli(self):
        with tempfile.TemporaryDirectory() as d:
            a,p,w,out = [Path(d)/k for k in ("a","p","w","out")]
            for path,data in [(a,self.a),(p,self.p),(w,self.w)]:
                path.write_bytes(data)
            flags = ["--trust-sha256",sha256(self.a),"--max-regret","0","--mode","mixed"]
            cmd = [sys.executable,"-B","-m","kvz_cost",a,p,w,*flags,"--out",out]
            subprocess.run(cmd,check=True,capture_output=True)
            self.assertNotEqual(subprocess.run(cmd,capture_output=True).returncode,0)
            self.assertEqual(out.read_bytes(),self.raw)
            code = ("import kvz_cost_verify as v,sys; "
                    "assert not {'kvz_cost','kvz_sequential','kvz_regions'}.intersection(sys.modules); v.main()")
            run = subprocess.run([sys.executable,"-B","-c",code,a,p,w,out,*flags,"--ticket","3","--y","1"],
                                 check=True,capture_output=True)
            self.assertEqual(json.loads(run.stdout)["step"]["next_cost"],"3")
