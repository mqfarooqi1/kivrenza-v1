import copy
import json
import threading
import unittest
from unittest.mock import patch

import kvz_workflow as workflow
from kvz_capabilities import sha256
from test_workflow import fixture


class IncrementalWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.spec, self.assets = fixture()
        self.session = workflow.IncrementalWorkflow()

    def execute(self, spec=None, assets=None, *, expected=None, **kwargs):
        spec = self.spec if spec is None else spec
        assets = self.assets if assets is None else assets
        plan = workflow.seal_workflow(spec, assets)
        with patch("kvz_workflow.run_contract", wraps=workflow.run_contract) as engine, \
             patch("kvz_workflow.comparison.recompute", wraps=workflow.comparison.recompute) as verifier:
            out = self.session.run(plan, assets, trusted_sha256=sha256(plan), **kwargs)
            if expected is not None:
                self.assertEqual((engine.call_count, verifier.call_count), (expected, expected))
        if out["status"] == "completed":
            self.assertTrue(workflow.verify_workflow(out["package"], plan, assets,
                trusted_sha256=sha256(plan))["verified"])
        return out

    @staticmethod
    def actions(out):
        return {d["stage"]: d["action"] for d in out["decisions"]}

    def test_cold_warm_parity_and_no_engine_or_independent_recompute(self):
        cold = self.execute(expected=3)
        warm = self.execute(expected=0)
        self.assertEqual(cold["package"], warm["package"])
        self.assertEqual(self.actions(cold), dict.fromkeys(("original","group-totals","merge"),"computed"))
        self.assertEqual(self.actions(warm), dict.fromkeys(("original","group-totals","merge"),"reused"))
        self.assertEqual((cold["generation"],warm["generation"]), (1,2))

    def test_early_cutoff_with_fresh_parent_lineage(self):
        first = self.execute(expected=3)
        data = self.assets["appointments.csv"]
        changed = dict(self.assets, **{"appointments.csv": data.replace(b"2025,18", b"2025,16").replace(b"2025,22", b"2025,24")})
        newer = self.execute(assets=changed, expected=1)
        self.assertEqual(self.actions(newer), {"original":"computed","group-totals":"reused","merge":"reused"})
        a,b = (json.loads(x["package"])["stages"] for x in (first,newer))
        self.assertNotEqual(a[0]["claim"], b[0]["claim"])
        self.assertEqual(a[1]["input"]["sha256"], b[1]["input"]["sha256"])
        self.assertNotEqual(a[1]["input"]["origin"],b[1]["input"]["origin"])
        self.assertNotEqual(a[2]["input"]["origin"],b[2]["input"]["origin"])
        self.assertEqual(a[1]["claim"],b[1]["claim"])
        self.assertEqual(a[2]["claim"],b[2]["claim"])
        plan=workflow.seal_workflow(self.spec,changed)
        full=workflow.run_workflow(plan,changed,trusted_sha256=sha256(plan))
        self.assertEqual(newer["package"],full["package"])

    def test_data_change_cascades(self):
        self.execute(expected=3)
        changed=dict(self.assets, **{"appointments.csv":self.assets["appointments.csv"].replace(b"2025,18",b"2025,20")})
        out=self.execute(assets=changed,expected=3)
        self.assertEqual(self.actions(out),dict.fromkeys(("original","group-totals","merge"),"computed"))
        self.assertTrue(all("input" in d["changes"] for d in out["decisions"]))

    def test_contract_and_program_changes_precise(self):
        self.execute(expected=3)
        spec=copy.deepcopy(self.spec)
        spec["stages"][1]["contract"]["limits"]["max_work"]+=1
        contract=self.execute(spec,expected=1)
        self.assertEqual(self.actions(contract),{"original":"reused","group-totals":"computed","merge":"reused"})
        self.assertEqual(contract["decisions"][1]["changes"],["contract"])
        changed=dict(self.assets, **{"workflow_totals.kvz":self.assets["workflow_totals.kvz"]+b"\n"})
        program=self.execute(spec,changed,expected=1)
        self.assertEqual(program["decisions"][1]["changes"],["program"])
        self.assertEqual(self.actions(program)["merge"],"reused")

    def test_independent_branch_reuse_and_new_stage(self):
        self.execute(expected=3)
        spec=copy.deepcopy(self.spec)
        extra=copy.deepcopy(spec["stages"][0])
        extra["id"]="independent"
        extra["input"]["asset"]="other.csv"
        spec["stages"].append(extra)
        changed=dict(self.assets, **{"other.csv":self.assets["appointments.csv"]})
        out=self.execute(spec,changed,expected=1)
        self.assertEqual(self.actions(out)["independent"],"computed")
        changed["appointments.csv"]=changed["appointments.csv"].replace(b"2025,18",b"2025,20")
        out=self.execute(spec,changed,expected=3)
        self.assertEqual(self.actions(out)["independent"],"reused")

    def test_rewired_equal_bytes_refreshes_lineage_and_eviction(self):
        first=self.execute(expected=3)
        spec=copy.deepcopy(self.spec)
        extra=copy.deepcopy(spec["stages"][0])
        extra["id"]="alternate"
        spec["stages"].append(extra)
        spec["stages"][1]["input"]["segments"][0]["stage"]="alternate"
        swapped=self.execute(spec,expected=1)
        records={r["id"]:r for r in json.loads(swapped["package"])["stages"]}
        self.assertEqual(self.actions(swapped)["group-totals"],"reused")
        self.assertEqual(records["group-totals"]["input"]["origin"]["sources"][0]["stage"],"alternate")
        self.assertEqual(self.execute(expected=0)["package"],first["package"])
        self.assertEqual(self.execute(spec,expected=1)["decisions"][0]["changes"],["new_stage"])

    def test_rejected_changed_condition_and_no_cache_pollution(self):
        self.execute(expected=3)
        spec=copy.deepcopy(self.spec)
        spec["stages"][-1]["contract"]["ensures"][0]["value"]=False
        denied=self.execute(spec,expected=None)
        self.assertEqual((denied["status"],denied["reason"]),("rejected","contract_postcondition_failed"))
        self.assertNotIn("package",denied)
        self.assertEqual(self.execute(expected=0)["generation"],2)

    def test_failed_revision_never_commits_cache(self):
        good=self.execute(expected=3)
        spec=copy.deepcopy(self.spec)
        spec["stages"][2]["contract"]["limits"]["max_work"]=0
        changed=dict(self.assets,**{"appointments.csv":self.assets["appointments.csv"].replace(b"2025,18",b"2025,20")})
        bad=self.execute(spec,changed,expected=3)
        self.assertEqual((bad["status"],bad["reason"]),("interrupted","stage_work_limit"))
        self.assertNotIn("package",bad)
        self.assertNotIn("decisions",bad)
        repeat=self.execute(expected=0)
        self.assertEqual(repeat["package"],good["package"])
        self.assertEqual(repeat["generation"],2)

    def test_limits_and_cancellation_apply_even_when_warm(self):
        self.execute(expected=3)
        event=threading.Event();event.set()
        bad=self.execute(expected=0,cancel_event=event)
        self.assertEqual(bad["reason"],"cancelled")
        spec=copy.deepcopy(self.spec);spec["limits"]["max_package_bytes"]=1
        bad=self.execute(spec,expected=0)
        self.assertEqual(bad["reason"],"workflow_package_limit")
        self.assertNotIn("package",bad)
        self.assertEqual(self.execute(expected=0)["generation"],2)

    def test_approval_required_even_when_warm(self):
        self.execute(expected=3)
        plan=workflow.seal_workflow(self.spec,self.assets)
        with self.assertRaisesRegex(workflow.WorkflowDenied,"workflow_approval_mismatch"):
            self.session.run(plan,self.assets,trusted_sha256="0"*64)
        changed=dict(self.assets,**{"appointments.csv":self.assets["appointments.csv"]+b"\n"})
        with self.assertRaisesRegex(workflow.WorkflowDenied,"workflow_asset_or_plan_mismatch"):
            self.session.run(plan,changed,trusted_sha256=sha256(plan))
        self.assertEqual(self.execute(expected=0)["generation"],2)

    def test_clear_and_session_isolation(self):
        first=self.execute(expected=3)
        plan=workflow.seal_workflow(self.spec,self.assets)
        with patch("kvz_workflow.run_contract",wraps=workflow.run_contract) as engine:
            fresh=workflow.IncrementalWorkflow().run(plan,self.assets,trusted_sha256=sha256(plan))
            self.assertEqual(engine.call_count,3)
        self.assertEqual(fresh["package"],first["package"])
        self.session.clear()
        self.assertEqual(self.execute(expected=3)["package"],first["package"])

    def test_returned_diagnostics_cannot_poison_cache(self):
        first=self.execute(expected=3)
        first["decisions"][0]["changes"].append("forged")
        first["package"]=b"forged"
        warm=self.execute(expected=0)
        self.assertEqual(warm["decisions"][0]["changes"],[])

    def test_reentrant_run_is_refused(self):
        plan=workflow.seal_workflow(self.spec,self.assets)
        original=workflow.run_contract
        def guarded(*args,**kwargs):
            with self.assertRaisesRegex(workflow.WorkflowDenied,"workflow_session_busy"):
                self.session.run(plan,self.assets,trusted_sha256=sha256(plan))
            return original(*args,**kwargs)
        with patch("kvz_workflow.run_contract",side_effect=guarded):
            out=self.session.run(plan,self.assets,trusted_sha256=sha256(plan))
        self.assertEqual(out["status"],"completed")


if __name__=="__main__":
    unittest.main()
