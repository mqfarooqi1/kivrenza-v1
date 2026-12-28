"""End-to-end strategy repair, counterexamples and certificate replay."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event
import unittest

from kvz_capabilities import canonical, sha256
from kvz_integer_verify import OptimizationDenied
from kvz_shift import solve_shift
from kvz_strategy import solve_strategy
from kvz_strategy_verify import verify_strategy
from shift_audit import history
from strategy_audit import audit, example


class StrategyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.args,cls.opts,cls.full = example()
        cls.base = cls.args[:4]
        cls.log,cls.shift,cls.guard = cls.args[4:]
        cls.proposal = solve_strategy(*cls.args,**cls.opts)
        cls.pin = dict(cls.opts,proposal=cls.proposal,trusted_proposal_sha256=sha256(cls.proposal))
        cls.trial = (*cls.base,cls.full,cls.shift,cls.guard)
        cls.result = solve_strategy(*cls.trial,**cls.pin)

    def guard_with(self,**kw):
        return canonical(dict(json.loads(self.guard),**kw))

    def extend(self,hits,total=100):
        data = json.loads(self.log)
        if hits:
            data["runs"].append(dict(x="1",y="1/4",count=hits))
        if total > hits:
            data["runs"].append(dict(x="1/4",y="1",count=total-hits))
        return canonical(data)

    def check(self,hits):
        args = (*self.base,self.extend(hits),self.shift,self.guard)
        return verify_strategy(solve_strategy(*args,**self.pin),*args,**self.pin)

    def test_partial_repair_hits_cap(self):
        r = verify_strategy(self.proposal,*self.args,**self.opts)
        self.assertEqual((r["old_x_share"],r["x_share"],r["training_saving"]),("3/5","2/5","49/90"))
        self.assertEqual(r["profiles"]["morning"]["increase"],"3/10")
        self.assertEqual(r["profiles"]["evening"]["increase"],"-1/2")
        self.assertEqual(r["action"],"collect_holdout")

    def test_zero_cap_keeps_current(self):
        g = self.guard_with(caps=dict(morning="0",evening="2"))
        proposal = solve_strategy(*self.base,self.log,self.shift,g,**self.opts)
        self.assertEqual(json.loads(proposal)["action"],"keep_current")
        with self.assertRaisesRegex(OptimizationDenied,"no_strategy_change"):
            solve_strategy(*self.base,self.full,self.shift,g,**dict(self.opts,proposal=proposal,
                           trusted_proposal_sha256=sha256(proposal)))

    def test_no_alert_no_change(self):
        log = history([("1","1/4",4)])
        shift = solve_shift(*self.base,log,**self.opts)
        r = solve_strategy(*self.base,log,shift,self.guard,**self.opts)
        self.assertEqual(json.loads(r)["action"],"keep_current")

    def test_opposite_direction(self):
        log = history([("1/4","1",300)])
        shift = solve_shift(*self.base,log,**self.opts)
        r = solve_strategy(*self.base,log,shift,self.guard,**self.opts)
        self.assertEqual(json.loads(r)["x_share"],"18/25")

    def test_holdout_only_and_split_run(self):
        r = verify_strategy(self.result,*self.trial,**self.pin)
        self.assertEqual((r["before"],r["after"],r["saving"]),("19/5","13/4","11/20"))
        self.assertEqual(r["action"],"request_approval")
        self.assertEqual(self.check(95),r)

    def test_exact_evidence_boundary(self):
        self.assertEqual(self.check(66)["action"],"request_approval")
        self.assertEqual(self.check(65)["reason"],"insufficient_evidence")
        self.assertEqual(self.check(50)["reason"],"margin_not_met")
        self.assertEqual(self.check(0)["action"],"keep_current")

    def test_wrong_horizon(self):
        for log in (self.log,self.extend(90,99),self.extend(90,101)):
            with self.assertRaises(OptimizationDenied):
                solve_strategy(*self.base,log,self.shift,self.guard,**self.pin)

    def test_changed_history(self):
        obj = json.loads(self.full)
        obj["runs"][0]["x"] = "1/3"
        with self.assertRaisesRegex(OptimizationDenied,"shift_history_changed"):
            solve_strategy(*self.base,canonical(obj),self.shift,self.guard,**self.pin)

    def test_pin_required_and_bound(self):
        for extra in (dict(proposal=self.proposal),dict(trusted_proposal_sha256="0"*64),
                      dict(proposal=self.proposal,trusted_proposal_sha256="0"*64)):
            with self.assertRaises(OptimizationDenied):
                verify_strategy(self.result,*self.trial,**self.opts,**extra)

    def test_guard_cannot_change_after_training(self):
        for g in (self.guard_with(margin="0"),self.guard_with(risk="1/2"),
                  self.guard_with(caps=dict(morning="1",evening="1"))):
            with self.assertRaises(OptimizationDenied):
                solve_strategy(*self.base,self.full,self.shift,g,**self.pin)

    def test_bad_policy(self):
        for kw in (dict(risk="1"),dict(risk="0"),dict(margin="-1"),dict(horizon=True),
                   dict(horizon=0),dict(horizon=5000),dict(caps={"morning":"1"}),
                   dict(caps=dict(morning="-1",evening="0")),dict(extra="1")):
            with self.assertRaises(OptimizationDenied):
                solve_strategy(*self.args[:-1],self.guard_with(**kw),**self.opts)

    def test_bad_inputs_and_cancel(self):
        stop = Event()
        stop.set()
        for kw in (dict(cancel_event=stop),dict(max_regret="1"),dict(alpha="1/10")):
            with self.assertRaises(OptimizationDenied):
                solve_strategy(*self.args,**dict(self.opts,**kw))
        with self.assertRaises(OptimizationDenied):
            solve_strategy(*self.base,self.log,b"{}",self.guard,**self.opts)

    def test_candidate_witness(self):
        for p,reason in (("1/5","profile_cap"),("1/2","not_optimal"),("1","direction_invalid")):
            raw = canonical(dict(json.loads(self.proposal),x_share=p))
            with self.assertRaisesRegex(OptimizationDenied,reason):
                verify_strategy(raw,*self.args,**self.opts)

    def test_modified_assessment(self):
        for kw in (dict(saving="1"),dict(holdout_sha256="0"*64),dict(action="adopt")):
            with self.assertRaises(OptimizationDenied):
                verify_strategy(canonical(dict(json.loads(self.result),**kw)),*self.trial,**self.pin)

    def test_replay_audit(self):
        self.assertEqual(audit(),json.loads(Path(__file__).with_name("strategy_audit_results.json").read_bytes()))

    def test_cli_roundtrip_in_detached_checker(self):
        with TemporaryDirectory() as temp:
            files = []
            for i,raw in enumerate(self.args):
                path = Path(temp)/str(i)
                path.write_bytes(raw)
                files.append(str(path))
            opts = ["--trust-sha256",self.opts["trusted_sha256"],"--max-regret","0","--mode","mixed"]
            code = "import sys,kvz_strategy_verify as v; v.main(); assert 'kvz_strategy' not in sys.modules"
            for name,expected in (("plan",self.proposal),("evaluation",self.result)):
                path = Path(temp)/name
                cmd = [sys.executable,"-B","-m","kvz_strategy",*files,*opts,"--out",str(path)]
                subprocess.run(cmd,capture_output=True,check=True)
                self.assertEqual(path.read_bytes(),expected)
                r = subprocess.run([sys.executable,"-B","-c",code,*files,str(path),*opts],
                                   capture_output=True,check=True)
                self.assertTrue(json.loads(r.stdout)["verified"])
                self.assertNotEqual(subprocess.run(cmd,capture_output=True).returncode,0)
                self.assertEqual(path.read_bytes(),expected)
                Path(files[4]).write_bytes(self.full)
                opts.extend(["--proposal",str(path),"--trust-proposal-sha256",sha256(expected)])
