import copy
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch

from kvz_capabilities import canonical,sha256
from kvz_counterfactual import seal_experiment,run_experiment
from kvz_decision import DecisionDenied,seal_decision,synthesize_decision,verify_decision
from decision_example import fixture


class RobustDecisionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.before,cls.after,experiment,cls.spec=fixture()
        cls.approval=seal_experiment(cls.before,cls.after,experiment)
        cls.experiment=run_experiment(cls.approval,cls.before,cls.after,trusted_sha256=sha256(cls.approval))
        cls.policy=seal_decision(cls.approval,cls.spec);cls.trust=sha256(cls.policy)
        cls.certificate=synthesize_decision(cls.policy,cls.approval,cls.experiment,
                                           cls.before,cls.after,trusted_sha256=cls.trust)

    def solve(self,spec):
        p=seal_decision(self.approval,spec)
        cert=synthesize_decision(p,self.approval,self.experiment,self.before,self.after,trusted_sha256=sha256(p))
        return json.loads(cert)

    def verify(self,cert=None):
        return verify_decision(self.certificate if cert is None else cert,self.policy,self.approval,
                    self.experiment,self.before,self.after,trusted_sha256=self.trust)

    def test_exact_robust_optimum_and_witnesses(self):
        obj=json.loads(self.certificate)
        self.assertEqual(obj["selected_mask"],2)
        self.assertEqual(obj["optimal_masks"],[2])
        self.assertEqual(obj["ranking"],[2,0,3])
        self.assertEqual(obj["pareto_frontier"],[0,2,3])
        c={x["decision_mask"]:x for x in obj["candidates"]}
        self.assertEqual([s["margin"] for s in c[0]["scenarios"]],["2","8"])
        self.assertEqual([s["margin"] for s in c[1]["scenarios"]],["6","-2"])
        self.assertEqual([s["margin"] for s in c[2]["scenarios"]],["6","12"])
        self.assertEqual([s["margin"] for s in c[3]["scenarios"]],["10","2"])
        self.assertEqual(c[2]["metrics"],{"maximin":"6","minimax_regret":"4","expected_margin":"15/2","min_cost":"2"})
        self.assertEqual(c[1]["violations"],[dict(code="margin_floor",uncertainty_mask=4,actual="-2",limit="1"),
                                               dict(code="claim_false",uncertainty_mask=4)])
        self.assertEqual(c[0]["comparison_to_selected"],
                   dict(status="inferior",criterion="maximin",candidate="2",selected="6"))
        self.assertEqual([u["oracle_margin"] for u in obj["uncertainty"]],["10","12"])

    def test_expected_value_selects_different_decision(self):
        spec=copy.deepcopy(self.spec);spec["objectives"]=["expected_margin","min_cost"]
        obj=self.solve(spec);self.assertEqual(obj["selected_mask"],3)
        self.assertEqual(obj["candidates"][3]["metrics"]["expected_margin"],"8")
        self.assertEqual(obj["candidates"][2]["comparison_to_selected"]["criterion"],"expected_margin")

    def test_budget_changes_oracle_and_rejects_cost(self):
        spec=copy.deepcopy(self.spec);spec["constraints"]["max_cost"]="1"
        obj=self.solve(spec);self.assertEqual(obj["selected_mask"],0)
        c=obj["candidates"][2]
        self.assertEqual(c["violations"][0]["code"],"cost_budget")
        self.assertIsNone(c["metrics"]["minimax_regret"])
        self.assertTrue(all(r["regret"] is None for r in c["scenarios"]))
        self.assertEqual([u["oracle_margin"] for u in obj["uncertainty"]],["6","8"])

    def test_pareto_dominance_with_exact_witness(self):
        spec=copy.deepcopy(self.spec)
        spec["costs"]={"adapt":"0","buffer":"0"}
        obj=self.solve(spec)
        self.assertEqual(obj["pareto_frontier"],[2,3])
        self.assertEqual(obj["candidates"][0]["dominated_by"],[2])
        self.assertFalse(obj["candidates"][1]["feasible"])

    def test_no_feasible_decision_is_certified_not_invented(self):
        spec=copy.deepcopy(self.spec);spec["constraints"]["min_margin"]="20"
        obj=self.solve(spec)
        self.assertEqual(obj["status"],"infeasible")
        self.assertIsNone(obj["selected_mask"])
        self.assertEqual(obj["optimal_masks"],[])
        self.assertEqual(obj["pareto_frontier"],[])
        self.assertTrue(all(c["violations"] for c in obj["candidates"]))

    def test_exact_tie_and_deterministic_selection(self):
        spec=copy.deepcopy(self.spec);spec["objectives"]=["maximin"]
        spec["constraints"]["max_cost"]="1"
        # No alternative is feasible under current floor; disable strict and
        # allow the negative margin, then tie with cost-only objective.
        spec["constraints"].update(max_cost="3",min_margin="-2",require_holds=False)
        spec["costs"]={"adapt":"0","buffer":"0"};spec["objectives"]=["min_cost"]
        obj=self.solve(spec);self.assertEqual(obj["optimal_masks"],[0,1,2,3])
        self.assertEqual(obj["selected_mask"],0)
        self.assertEqual(obj["candidates"][3]["comparison_to_selected"]["status"],"objective_tie")

    def test_zero_weight_uncertainty_still_enforces_robustness(self):
        spec=copy.deepcopy(self.spec);spec["weights"]=[dict(enabled=[],weight="1"),
                                                   dict(enabled=["demand"],weight="0")]
        obj=self.solve(spec)
        self.assertFalse(obj["candidates"][1]["feasible"])
        self.assertEqual(obj["candidates"][1]["metrics"]["expected_margin"],"6")

    def test_policy_normalisation_and_reject_bad_inputs(self):
        spec=copy.deepcopy(self.spec);spec["decisions"].reverse();spec["weights"].reverse()
        spec["costs"]["buffer"]="2.0";spec["weights"][1]["weight"]="0.75"
        self.assertEqual(seal_decision(self.approval,spec),self.policy)
        for mode in ("overlap","missing","bad_weight","bad_cost","float","duplicate_weights","objective","empty"):
            spec=copy.deepcopy(self.spec)
            if mode=="overlap":spec["uncertainties"].append("adapt")
            elif mode=="missing":spec["decisions"].pop()
            elif mode=="bad_weight":spec["weights"][0]["weight"]="1"
            elif mode=="bad_cost":spec["costs"]["adapt"]="-1"
            elif mode=="float":spec["costs"]["adapt"]=1.0
            elif mode=="duplicate_weights":spec["weights"][1]["enabled"]=[]
            elif mode=="objective":spec["objectives"]=["maximin","maximin"]
            else:spec["decisions"]=[]
            with self.subTest(mode=mode),self.assertRaises(DecisionDenied):
                seal_decision(self.approval,spec)

    def test_independent_verification_rejects_forged_evidence(self):
        with patch("kvz_workflow.run_contract",side_effect=AssertionError("engine invoked")), \
             patch("kvz_counterfactual.IncrementalWorkflow",side_effect=AssertionError("cache invoked")):
            self.assertTrue(self.verify()["verified"])
        for mode in ("selection","regret","frontier","omitted","oracle","violation"):
            obj=json.loads(self.certificate)
            if mode=="selection":obj["selected_mask"]=3
            elif mode=="regret":obj["candidates"][2]["metrics"]["minimax_regret"]="0"
            elif mode=="frontier":obj["pareto_frontier"]=[2]
            elif mode=="omitted":obj["candidates"].pop()
            elif mode=="oracle":obj["uncertainty"][0]["oracle_margin"]="999"
            else:obj["candidates"][1]["violations"]=[]
            with self.subTest(mode=mode),self.assertRaisesRegex(DecisionDenied,"decision_certificate_mismatch"):
                self.verify(canonical(obj))
        obj=json.loads(self.experiment);obj["scenarios"][0]["margin"]="999"
        with self.assertRaisesRegex(DecisionDenied,"experiment_certificate_mismatch"):
            synthesize_decision(self.policy,self.approval,canonical(obj),self.before,self.after,trusted_sha256=self.trust)

    def test_approval_and_cancel(self):
        with self.assertRaisesRegex(DecisionDenied,"decision_approval_mismatch"):
            synthesize_decision(self.policy,self.approval,self.experiment,self.before,self.after,trusted_sha256="0"*64)
        obj=json.loads(self.policy);obj["experiment_sha256"]="0"*64;forged=canonical(obj)
        with self.assertRaisesRegex(DecisionDenied,"decision_experiment_mismatch"):
            synthesize_decision(forged,self.approval,self.experiment,self.before,self.after,trusted_sha256=sha256(forged))
        event=threading.Event();event.set()
        with self.assertRaisesRegex(DecisionDenied,"cancelled"):
            synthesize_decision(self.policy,self.approval,self.experiment,self.before,self.after,
                                trusted_sha256=self.trust,cancel_event=event)
        spec=copy.deepcopy(self.spec);spec["limits"]["max_certificate_bytes"]=1
        with self.assertRaisesRegex(DecisionDenied,"decision_certificate_limit"):self.solve(spec)

    def test_cli_exact_and_exclusive(self):
        with TemporaryDirectory() as d:
            root=Path(d);ap=root/"approval";ap.write_bytes(self.approval)
            exp=root/"experiment";exp.write_bytes(self.experiment)
            spec=root/"spec";spec.write_bytes(canonical(self.spec))
            policy=root/"policy";cert=root/"certificate"
            cli=[sys.executable,"-B","kvz_decision.py"]
            r=subprocess.run(cli+["seal",str(ap),str(spec),"--out",str(policy)],capture_output=True,text=True)
            self.assertEqual(r.returncode,0,r.stderr)
            self.assertEqual(policy.read_bytes(),self.policy)
            args=[str(policy),str(ap),str(exp),"--trust-sha256",self.trust]
            for side,ep in (("before",self.before),("after",self.after)):
                plan=root/(side+".plan");plan.write_bytes(ep.plan)
                args+=["--"+side+"-plan",str(plan)]
                for name,raw in ep.assets.items():
                    f=root/(side+"-"+name);f.write_bytes(raw)
                    args+=["--"+side+"-bind",name+"="+str(f)]
            r=subprocess.run(cli+["run",*args,"--out",str(cert)],capture_output=True,text=True)
            self.assertEqual(r.returncode,0,r.stderr)
            self.assertEqual(cert.read_bytes(),self.certificate)
            r=subprocess.run(cli+["verify",*args,str(cert)],capture_output=True,text=True)
            self.assertEqual(r.returncode,0,r.stderr)
            self.assertTrue(json.loads(r.stdout)["verified"])
            self.assertEqual(subprocess.run(cli+["run",*args,"--out",str(cert)],capture_output=True).returncode,2)


if __name__=="__main__":unittest.main()
