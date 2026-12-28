import copy
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch
from fractions import Fraction

from kvz_capabilities import canonical,sha256
from kvz_counterfactual import (Endpoint,ExperimentDenied,seal_experiment,run_experiment,
    verify_experiment,_attribute)
from kvz_workflow import seal_workflow
from counterfactual_example import fixture


class CounterfactualTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.before,cls.after,cls.spec,cls.workflow=fixture()
        cls.approval=seal_experiment(cls.before,cls.after,cls.spec)
        cls.trust=sha256(cls.approval)
        cls.certificate=run_experiment(cls.approval,cls.before,cls.after,trusted_sha256=cls.trust)

    def verify(self,certificate=None):
        return verify_experiment(self.certificate if certificate is None else certificate,
               self.approval,self.before,self.after,trusted_sha256=self.trust)

    def test_full_factorial_exact_interaction(self):
        obj=json.loads(self.certificate)
        rows=obj["scenarios"]
        self.assertEqual([r["margin"] for r in rows],["4","2","2","-2"])
        self.assertEqual([r["holds"] for r in rows],[True,True,True,False])
        self.assertEqual([r["factors"] for r in rows],[[],["data"],["program"],["data","program"]])
        a=obj["attribution"]
        self.assertEqual([t["effect"] for t in a["effects"]],["-2","-2","-2"])
        self.assertEqual(a["shapley"],{"data":"-3","program":"-3"})
        self.assertEqual(a["delta"],"-6")
        self.assertEqual(a["minimal_flip_sets"],[["data","program"]])
        self.assertEqual(a["minimum_flip_size"],2)
        self.assertEqual(len(a["truth_transition_edges"]),2)

    def test_independent_verification_no_engine_or_cache(self):
        with patch("kvz_workflow.run_contract",side_effect=AssertionError("engine invoked")), \
             patch("kvz_counterfactual.IncrementalWorkflow",side_effect=AssertionError("cache invoked")):
            self.assertTrue(self.verify()["verified"])

    def test_approval_exact_partition_and_determinism(self):
        spec=copy.deepcopy(self.spec);spec["factors"].reverse()
        self.assertEqual(seal_experiment(self.before,self.after,spec),self.approval)
        obj=json.loads(self.approval)
        self.assertEqual(obj["scenarios"][0]["workflow_sha256"],sha256(self.before.plan))
        self.assertEqual(obj["scenarios"][-1]["workflow_sha256"],sha256(self.after.plan))
        for mode in ("omit","duplicate","unchanged","too_many"):
            spec=copy.deepcopy(self.spec)
            if mode=="omit":spec["factors"].pop()
            elif mode=="duplicate":spec["factors"][1]["assets"].append("data.csv")
            elif mode=="unchanged":spec["factors"][1]["assets"].append("decision.kvz")
            else:spec["factors"]*=3
            with self.subTest(mode=mode),self.assertRaises(ExperimentDenied):
                seal_experiment(self.before,self.after,spec)

    def test_combined_approval_and_exact_assets(self):
        with self.assertRaisesRegex(ExperimentDenied,"experiment_approval_mismatch"):
            run_experiment(self.approval,self.before,self.after,trusted_sha256="0"*64)
        obj=json.loads(self.approval);obj["scenarios"][1]["workflow_sha256"]="0"*64
        forged=canonical(obj)
        with self.assertRaisesRegex(ExperimentDenied,"experiment_asset_or_plan_mismatch"):
            run_experiment(forged,self.before,self.after,trusted_sha256=sha256(forged))
        changed=dict(self.after.assets,**{"data.csv":self.after.assets["data.csv"]+b"\n"})
        invalid=Endpoint(self.after.plan,changed)
        with self.assertRaisesRegex(ExperimentDenied,"workflow_asset_or_plan_mismatch"):
            verify_experiment(self.certificate,self.approval,self.before,invalid,trusted_sha256=self.trust)

    def test_forged_effect_margin_scenario_and_minimal_sets(self):
        for mode in ("effect","margin","mask","minimal","shapley","order"):
            obj=json.loads(self.certificate)
            if mode=="effect":obj["attribution"]["effects"][2]["effect"]="0"
            elif mode=="margin":obj["scenarios"][1]["margin"]="999"
            elif mode=="mask":obj["scenarios"].pop()
            elif mode=="minimal":obj["attribution"]["minimal_flip_sets"]=[["data"]]
            elif mode=="shapley":obj["attribution"]["shapley"]["data"]="0"
            else:obj["scenarios"].reverse()
            with self.subTest(mode=mode),self.assertRaisesRegex(ExperimentDenied,"experiment_certificate_mismatch"):
                self.verify(canonical(obj))
        with self.assertRaisesRegex(ExperimentDenied,"experiment_certificate_mismatch"):
            self.verify(self.certificate+b"\n")

    def test_query_and_graph_changes_rejected(self):
        changed=dict(self.after.assets,**{"decision.kvz":self.after.assets["decision.kvz"].replace(b"below",b"above")})
        end=Endpoint(seal_workflow(self.workflow,changed),changed)
        spec=copy.deepcopy(self.spec);spec["factors"][1]["assets"].append("decision.kvz")
        with self.assertRaisesRegex(ExperimentDenied,"target_query_changed"):
            seal_experiment(self.before,end,spec)
        workflow=copy.deepcopy(self.workflow)
        workflow["stages"][1]["input"]["segments"][0]["fields"][0]={"literal":"B"}
        end=Endpoint(seal_workflow(workflow,self.after.assets),self.after.assets)
        with self.assertRaisesRegex(ExperimentDenied,"unsupported_endpoint_structure"):
            seal_experiment(self.before,end,self.spec)

    def test_hybrid_must_pass_contract_and_fails_atomically(self):
        workflow=copy.deepcopy(self.workflow)
        # The new endpoint permits a false claim; the original policy requires
        # a true claim. Switching data and program without policy fails.
        before_workflow=copy.deepcopy(workflow)
        before_workflow["stages"][1]["contract"]["ensures"]=[dict(id="hold",path="/result/answers/mean/holds",op="eq",value=True)]
        before=Endpoint(seal_workflow(before_workflow,self.before.assets),self.before.assets)
        after=Endpoint(seal_workflow(workflow,self.after.assets),self.after.assets)
        spec=copy.deepcopy(self.spec)
        spec["factors"].append(dict(id="policy",assets=[],contracts=["decision"]))
        approval=seal_experiment(before,after,spec);h=sha256(approval)
        with self.assertRaises(ExperimentDenied) as cm:
            run_experiment(approval,before,after,trusted_sha256=h)
        self.assertEqual(cm.exception.code,"scenario_contract_postcondition_failed")
        # The exact same invalid world also prevents independent certification.
        with self.assertRaisesRegex(ExperimentDenied,"scenario_contract_postcondition_failed"):
            verify_experiment(self.certificate,approval,before,after,trusted_sha256=h)

    def test_four_factor_full_bounded_design_with_policies(self):
        workflow=copy.deepcopy(self.workflow)
        for stage in workflow["stages"]:stage["contract"]["limits"]["max_work"]+=1
        after=Endpoint(seal_workflow(workflow,self.after.assets),self.after.assets)
        spec=copy.deepcopy(self.spec)
        spec["factors"]+= [dict(id="policy-"+stage["id"],assets=[],contracts=[stage["id"]])
                           for stage in workflow["stages"]]
        approval=seal_experiment(self.before,after,spec);h=sha256(approval)
        self.assertEqual(len(json.loads(approval)["scenarios"]),16)
        certificate=run_experiment(approval,self.before,after,trusted_sha256=h)
        obj=json.loads(certificate)
        self.assertEqual(len(obj["scenarios"]),16)
        self.assertEqual(obj["attribution"]["shapley"],
                         {"data":"-3","program":"-3","policy-decision":"0","policy-original":"0"})
        self.assertEqual(obj["attribution"]["minimal_flip_sets"],[["data","program"]])
        self.assertTrue(verify_experiment(certificate,approval,self.before,after,trusted_sha256=h)["verified"])

    def test_cancellation_and_certificate_bound(self):
        event=threading.Event();event.set()
        with self.assertRaisesRegex(ExperimentDenied,"cancelled"):
            run_experiment(self.approval,self.before,self.after,trusted_sha256=self.trust,cancel_event=event)
        spec=copy.deepcopy(self.spec);spec["limits"]["max_certificate_bytes"]=1
        approval=seal_experiment(self.before,self.after,spec)
        with self.assertRaisesRegex(ExperimentDenied,"experiment_certificate_limit"):
            verify_experiment(self.certificate,approval,self.before,self.after,trusted_sha256=sha256(approval))

    def test_fractional_shapley_and_nonmonotone_minimal_sets(self):
        # A nonmonotone exact truth table, including an intermediate flip
        # that disappears in the final world. Allocation remains efficient.
        factors=[{"id":"a"},{"id":"b"},{"id":"c"}]
        values=["1","-1/3","2","3","2","-2","-1","4/3"]
        rows=[dict(margin=v,holds=Fraction(v)>0,
                   factors=[f["id"] for i,f in enumerate(factors) if m&(1<<i)])
              for m,v in enumerate(values)]
        result=_attribute(rows,factors)
        self.assertEqual(result["minimal_flip_sets"],[["a"],["b","c"]])
        self.assertTrue(result["final_holds"])
        self.assertEqual(sum(map(Fraction,result["shapley"].values())),Fraction(1,3))
        # Reconstruct every value from baseline plus subset interactions.
        effects={e["mask"]:Fraction(e["effect"]) for e in result["effects"]}
        for mask,val in enumerate(values):
            self.assertEqual(Fraction(values[0])+sum(v for m,v in effects.items() if m&mask==m),Fraction(val))

    def test_cli_roundtrip_and_exclusive_output(self):
        with TemporaryDirectory() as d:
            root=Path(d);args=[]
            for side,ep in (("before",self.before),("after",self.after)):
                plan=root/(side+".plan");plan.write_bytes(ep.plan)
                args+=["--"+side+"-plan",str(plan)]
                for name,raw in ep.assets.items():
                    p=root/(side+"-"+name);p.write_bytes(raw)
                    args+=["--"+side+"-bind",name+"="+str(p)]
            spec=root/"spec.json";spec.write_bytes(canonical(self.spec))
            approval=root/"approval.json";cert=root/"certificate.json"
            cli=[sys.executable,"-B","kvz_counterfactual.py"]
            r=subprocess.run(cli+["seal",str(spec),*args,"--out",str(approval)],capture_output=True,text=True)
            self.assertEqual(r.returncode,0,r.stderr)
            self.assertEqual(approval.read_bytes(),self.approval)
            self.assertEqual(subprocess.run(cli+["seal",str(spec),*args,"--out",str(approval)],capture_output=True).returncode,2)
            flags=[str(approval),*args,"--trust-sha256",self.trust]
            r=subprocess.run(cli+["run",*flags,"--out",str(cert)],capture_output=True,text=True)
            self.assertEqual(r.returncode,0,r.stderr)
            self.assertEqual(cert.read_bytes(),self.certificate)
            r=subprocess.run(cli+["verify",*flags,str(cert)],capture_output=True,text=True)
            self.assertEqual(r.returncode,0,r.stderr)
            self.assertTrue(json.loads(r.stdout)["verified"])


if __name__=="__main__":unittest.main()
