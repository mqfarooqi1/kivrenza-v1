"""Workload change detection, cost comparisons and independent replay."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Event
import unittest

from kvz_capabilities import canonical
from kvz_cost import solve_cost
from kvz_integer_verify import OptimizationDenied
from kvz_shift import solve_shift
from kvz_shift_verify import verify_shift
from shift_audit import audit, baseline, history


class ShiftTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inputs, cls.opts = baseline()
        cls.prefix = [("1/4","1",5), ("1","1/4",5)]*3
        cls.log = Path(__file__).with_name("shift.example.json").read_bytes()
        cls.proof = solve_shift(*cls.inputs,cls.log,**cls.opts)

    def solve(self, log, **kw):
        return solve_shift(*self.inputs, log, **dict(self.opts,**kw))

    def check(self, log, **kw):
        return verify_shift(self.solve(log,**kw), *self.inputs,log,**dict(self.opts,**kw))

    def test_savings_even_at_constant_cost(self):
        r = self.check(self.log)
        self.assertEqual(r["observations"],270)
        self.assertEqual((r["threshold"],r["means"]["cost"]),("220","19/5"))
        self.assertEqual((r["action"],r["review_orders"]),("review_order",["y"]))
        self.assertEqual([(a["signal"],a["at"]) for a in r["alerts"]],
                         [("second_after_x_high",130),("second_after_y_low",130),("save_y",190)])

    def test_expensive_for_both(self):
        r = self.check(history(self.prefix+[("1","1",40)]))
        self.assertEqual((r["action"],r["review_orders"]),("investigate",[]))
        self.assertEqual([e["signal"] for e in r["alerts"]],["both_need_second_high","cost_high"])

    def test_single_order_has_no_saving_against_itself(self):
        a,p,w,_ = self.inputs
        opts = dict(self.opts,mode="single")
        cost = solve_cost(a,p,w,**opts)
        r = json.loads(solve_shift(a,p,w,cost,self.log,**opts))
        self.assertEqual(r["means"]["save_y"],"0")
        self.assertNotIn("y",r["review_orders"])

    def test_tightening_risk_or_margin(self):
        for kw in ({"min_saving":"2"},{"alpha":"1/1000000"}):
            r = self.check(self.log,**kw)
            self.assertEqual(r["review_orders"],[])

    def test_latched_first_crossing(self):
        log = history(self.prefix+[("1","1/4",160)])
        self.assertEqual(self.check(history(self.prefix+[("1","1/4",159)]))["review_orders"],[])
        old = self.solve(log)
        r = self.check(history(self.prefix+[("1","1/4",160)]+self.prefix*4),previous=old)
        self.assertTrue(r["prefix_checked"])
        self.assertIn(json.loads(old)["alerts"][-1],r["alerts"])

    def test_equivalent_prefix_inside_run(self):
        old = self.solve(history([("1/2","1",2)]))
        log = history([("2/4","1",1),("1/2","1",4)])
        self.assertEqual(self.solve(log,previous=old),self.solve(history([("1/2","1",5)])))

    def test_strict_extension(self):
        old = self.solve(history(self.prefix))
        for rows in (self.prefix,self.prefix[:-1],list(reversed(self.prefix))*2):
            with self.assertRaises(OptimizationDenied):
                self.solve(history(rows),previous=old)
        for kw in (dict(previous=old,alpha="1/10"),
                   dict(previous=canonical(dict(json.loads(old),action="investigate")))):
            with self.assertRaises(OptimizationDenied):
                self.solve(self.log,**kw)

    def test_reject_edited_certificate(self):
        obj = json.loads(self.proof)
        for field,value in (("action","monitor"),("alerts",[]),("review_orders",["x"]),
                            ("threshold","219"),("observations",271),("means",{})):
            with self.assertRaises(OptimizationDenied):
                verify_shift(canonical(dict(obj,**{field:value})),*self.inputs,self.log,**self.opts)

    def test_reject_modified_cost_or_workload(self):
        a,p,w,c = self.inputs
        bad = json.loads(c)
        bad["result"]["worst_mean_cost"] = "0"
        workload = json.loads(w)
        workload["profiles"]["morning"][0]["count"] = 8
        for inputs in ((a,p,w,canonical(bad)),(a,p,canonical(workload),c)):
            with self.assertRaises(OptimizationDenied):
                solve_shift(*inputs,self.log,**self.opts)

    def test_require_paired_exact_readings(self):
        for log in (history([]), history([("-1","0",1)]),history([("0","2",1)]),
                    history([("1",None,1)]),history([("0","0",1)]).replace(b'"x":"0",',b''),
                    b'{"runs":[],"runs":[]}'):
            with self.assertRaises(OptimizationDenied):
                self.solve(log)

    def test_count_and_expansion_budget(self):
        for n in (0,True,-1,"3",5000):
            with self.assertRaises(OptimizationDenied):
                self.solve(history([("0","1",n)]))

    def test_invalid_parameters(self):
        for kw in (dict(alpha="0"),dict(alpha="1"),dict(alpha="-1/3"),dict(min_saving="-1"),
                   dict(mode="single"),dict(trusted_sha256="0"*64)):
            with self.assertRaises(OptimizationDenied):
                self.solve(self.log,**kw)

    def test_cancel(self):
        stop = Event()
        stop.set()
        with self.assertRaises(OptimizationDenied):
            self.solve(self.log,cancel_event=stop)

    def test_audit_reproducible(self):
        actual = audit()
        self.assertEqual(actual,json.loads(Path(__file__).with_name("shift_audit_results.json").read_bytes()))
        self.assertEqual(actual["null_check"]["null_probability"],"37/16777216")

    def test_independent_cli_and_exclusive_output(self):
        with tempfile.TemporaryDirectory() as temp:
            files = []
            for i,raw in enumerate((*self.inputs,self.log)):
                path = Path(temp)/str(i)
                path.write_bytes(raw)
                files.append(str(path))
            out = Path(temp)/"proof"
            opts = ["--trust-sha256",self.opts["trusted_sha256"],"--max-regret","0","--mode","mixed"]
            cmd = [sys.executable,"-B","-m","kvz_shift",*files,*opts,"--out",str(out)]
            subprocess.run(cmd,check=True,capture_output=True)
            self.assertEqual(out.read_bytes(),self.proof)
            code = "import sys,kvz_shift_verify as v; v.main(); assert 'kvz_shift' not in sys.modules"
            r = subprocess.run([sys.executable,"-B","-c",code,*files,str(out),*opts],
                               capture_output=True,check=True)
            self.assertTrue(json.loads(r.stdout)["verified"])
            out.write_bytes(b"keep")
            self.assertNotEqual(subprocess.run(cmd,capture_output=True).returncode,0)
            self.assertEqual(out.read_bytes(),b"keep")
