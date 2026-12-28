import copy
import csv
import io
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch

from kivrenza import run
from kvz_capabilities import canonical,sha256
from kvz_workflow import (seal_workflow,run_workflow,verify_workflow,
    WorkflowDenied,_materialise)
import kivrenza_comparison_verify as comparison


ASSETS=("ask.kvz","appointments.csv","workflow_totals.kvz","workflow_merge.kvz")


def fixture():
    assets={k:Path(k).read_bytes() for k in ASSETS}
    spec=json.loads(Path("workflow.example.json").read_text(encoding="utf-8"))
    return spec,assets


class WorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec,assets=fixture()
        cls.plan=seal_workflow(spec,assets)
        cls.result=run_workflow(cls.plan,assets,trusted_sha256=sha256(cls.plan))
        if cls.result["status"]!="completed":
            raise AssertionError(cls.result)
        cls.package=cls.result["package"]

    def test_certified_fanin_and_actual_bytes(self):
        obj=json.loads(self.package)
        self.assertEqual([x["id"] for x in obj["stages"]],["original","group-totals","merge"])
        first,second,third=obj["stages"]
        self.assertEqual(second["input"]["sha256"],sha256(b"year,total\r\n2025,20\r\n2026,10\r\n"))
        self.assertEqual(third["input"]["sha256"],sha256(b"year,total\r\n2025,20\r\n2026,10\r\n2025,20\r\n2026,10\r\n"))
        self.assertEqual(third["claim"]["result"]["counts"],{"2025":2,"2026":2})
        self.assertEqual(third["claim"]["result"]["answers"]["sum"]["values"],{"2025":"40","2026":"20"})
        self.assertEqual(third["input"]["origin"]["sources"],[
            {"stage":"original","claim_sha256":sha256(canonical(first["claim"]))},
            {"stage":"group-totals","claim_sha256":sha256(canonical(second["claim"]))}])

    def test_independent_replay_without_interpreter(self):
        _,assets=fixture()
        with patch("kvz_workflow.run_contract",side_effect=AssertionError("interpreter invoked")),\
             patch("kivrenza._execute",side_effect=AssertionError("engine invoked")):
            checked=verify_workflow(self.package,self.plan,assets,trusted_sha256=sha256(self.plan))
        self.assertEqual((checked["verified"],checked["stages"],checked["handoff_segments"]),(True,3,3))

    def test_deterministic_plan_and_reexecution(self):
        spec,assets=fixture()
        spec["stages"].reverse()
        self.assertEqual(self.plan,seal_workflow(spec,dict(reversed(list(assets.items())))))
        outcome=run_workflow(self.plan,assets,trusted_sha256=sha256(self.plan))
        self.assertEqual(outcome["package"],self.package)

    def test_forged_claim_and_handoff_fail_independent_replay(self):
        _,assets=fixture()
        for mode in ("claim","handoff","contract","order","truncated"):
            obj=json.loads(self.package)
            if mode=="claim":
                obj["stages"][0]["claim"]["result"]["answers"]["mean"]["values"]["2026"]="9"
                obj["stages"][1]["input"]["origin"]["sources"][0]["claim_sha256"]=sha256(canonical(obj["stages"][0]["claim"]))
            elif mode=="handoff":obj["stages"][1]["input"]["sha256"]="0"*64
            elif mode=="contract":obj["stages"][2]["preconditions"]=[]
            elif mode=="order":obj["stages"].reverse()
            else:obj["stages"].pop()
            with self.subTest(mode=mode),self.assertRaisesRegex(WorkflowDenied,"workflow_package_mismatch"):
                verify_workflow(canonical(obj),self.plan,assets,trusted_sha256=sha256(self.plan))
        with self.assertRaisesRegex(WorkflowDenied,"workflow_package_mismatch"):
            verify_workflow(self.package+b"\n",self.plan,assets,trusted_sha256=sha256(self.plan))

    def test_approval_and_exact_assets(self):
        spec,assets=fixture()
        with self.assertRaisesRegex(WorkflowDenied,"workflow_approval_mismatch"):
            run_workflow(self.plan,assets,trusted_sha256="0"*64)
        changed=dict(assets,**{"appointments.csv":assets["appointments.csv"]+b"\n"})
        with self.assertRaisesRegex(WorkflowDenied,"workflow_asset_or_plan_mismatch"):
            verify_workflow(self.package,self.plan,changed,trusted_sha256=sha256(self.plan))
        with self.assertRaisesRegex(WorkflowDenied,"unused_workflow_asset"):
            seal_workflow(spec,dict(assets,**{"secret.csv":b"not approved"}))

    def test_invalid_dag_and_stage_syntax(self):
        spec,assets=fixture()
        spec["stages"][2]["input"]["segments"][0]["stage"]="absent"
        with self.assertRaisesRegex(WorkflowDenied,"invalid_dependency"):
            seal_workflow(spec,assets)
        spec,assets=fixture()
        spec["stages"][0]["input"]={"alias":"appointments.csv","columns":["year","days"],
                        "segments":[{"stage":"merge","path":"/result/answers/mean/values",
                                     "fields":[{"key":True},{"path":""}]}]}
        del assets["appointments.csv"]
        with self.assertRaisesRegex(WorkflowDenied,"workflow_cycle"):
            seal_workflow(spec,assets)
        spec,assets=fixture()
        assets["ask.kvz"]=Path("within.kvz").read_bytes()
        with self.assertRaisesRegex(WorkflowDenied,"unsupported_certified_program"):
            seal_workflow(spec,assets)

    def test_atomic_denial_and_no_unverified_handoff(self):
        spec,assets=fixture()
        for mutation,code in (
            ("false_ensure","contract_postcondition_failed"),
            ("bad_path","handoff_path_missing"),
            ("fraction","contract_column_type"),
            ("boolean","handoff_not_exact_scalar")):
            policy=copy.deepcopy(spec)
            if mutation=="false_ensure":
                policy["stages"][2]["contract"]["ensures"][0]["value"]=False
            elif mutation=="bad_path":
                policy["stages"][1]["input"]["segments"][0]["path"]="/missing"
            elif mutation=="fraction":
                policy["stages"][1]["input"]["segments"][0]["path"]="/result/answers/p90/values"
            else:
                seg=policy["stages"][1]["input"]["segments"][0]
                seg.update(path="/result/answers",fields=[{"literal":"2026"},{"path":"/holds"}])
            plan=seal_workflow(policy,assets)
            outcome=run_workflow(plan,assets,trusted_sha256=sha256(plan))
            self.assertEqual((outcome["status"],outcome["reason"]),("rejected",code),outcome)
            self.assertNotIn("package",outcome)

    def test_engine_disagreement_fails_closed(self):
        spec,assets=fixture()
        report=run("ask.kvz")
        report["answers"]["mean"]["values"]["2026"]="9"
        with patch("kvz_workflow.run_contract",return_value=dict(status="completed",report=report)):
            out=run_workflow(self.plan,assets,trusted_sha256=sha256(self.plan))
        self.assertEqual((out["status"],out["reason"],out["stage"]),("rejected","engine_claim_mismatch","original"))
        self.assertNotIn("package",out)

    def test_budget_cancel_and_package_limit(self):
        spec,assets=fixture()
        spec["stages"][0]["contract"]["limits"]["max_work"]=0
        p=seal_workflow(spec,assets)
        out=run_workflow(p,assets,trusted_sha256=sha256(p))
        self.assertEqual((out["status"],out["reason"]),("interrupted","stage_work_limit"))
        self.assertNotIn("package",out)
        spec,assets=fixture()
        spec["limits"]["max_package_bytes"]=1
        p=seal_workflow(spec,assets)
        out=run_workflow(p,assets,trusted_sha256=sha256(p))
        self.assertEqual((out["status"],out["reason"]),("rejected","workflow_package_limit"))
        self.assertNotIn("package",out)
        event=threading.Event();event.set()
        with patch("kvz_workflow.run_contract") as engine:
            out=run_workflow(self.plan,assets,trusted_sha256=sha256(self.plan),cancel_event=event)
            self.assertEqual((out["status"],out["reason"]),("interrupted","cancelled"))
            engine.assert_not_called()
        with self.assertRaisesRegex(WorkflowDenied,"cancelled"):
            verify_workflow(self.package,self.plan,assets,trusted_sha256=sha256(self.plan),cancel_event=event)

    def test_csv_escaping_and_replay_checkpoint(self):
        stage={"id":"out","input":{"alias":"out.csv","columns":["label","value"],
               "segments":[{"stage":"before","path":"/rows","fields":[{"key":True},{"path":""}]}]}}
        raw,binding=_materialise(stage,{},{"before":{"rows":{"A,\rB":"19","C\"D":"20"}}},lambda:None)
        self.assertEqual(list(csv.reader(io.StringIO(raw.decode(),newline=""))),
                         [["label","value"],["A,\rB","19"],['C"D',"20"]])
        self.assertEqual(binding["sha256"],sha256(raw))
        s,assets=fixture()
        calls=[]
        expected=comparison.recompute(assets["ask.kvz"],assets["appointments.csv"],check=lambda:calls.append(1))
        self.assertGreater(len(calls),1)
        self.assertEqual(expected,json.loads(self.package)["stages"][0]["claim"])

    def test_cli_exclusive_outputs(self):
        with TemporaryDirectory() as t:
            root=Path(t);plan=root/"plan.json";package=root/"package.json"
            cmd=[sys.executable,"-B","kvz_workflow.py"]
            bind=[arg for name in ASSETS for arg in ("--bind",name+"="+name)]
            args=["seal","workflow.example.json",*bind,"--out",str(plan)]
            out=subprocess.run(cmd+args,capture_output=True,text=True)
            self.assertEqual(out.returncode,0,out.stderr)
            h=json.loads(out.stdout)["workflow_sha256"]
            outcome=subprocess.run(cmd+["run",str(plan),*bind,"--trust-sha256",h,"--out",str(package)],
                                   capture_output=True,text=True)
            self.assertEqual(outcome.returncode,0,outcome.stderr)
            self.assertEqual(package.read_bytes(),self.package)
            verified=subprocess.run(cmd+["verify",str(plan),str(package),*bind,"--trust-sha256",h],
                                    capture_output=True,text=True)
            self.assertEqual(verified.returncode,0,verified.stderr)
            self.assertTrue(json.loads(verified.stdout)["verified"])
            self.assertEqual(subprocess.run(cmd+args,capture_output=True).returncode,2)


if __name__=="__main__":
    unittest.main()
