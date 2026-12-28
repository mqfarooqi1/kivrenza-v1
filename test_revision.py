import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import sys
import threading
import unittest
from unittest.mock import patch

from kvz_capabilities import canonical,sha256
from kvz_workflow import seal_workflow,run_workflow
from kvz_revision import (Revision,RevisionDenied,certify_revision,verify_revision,
                          _patch,_PatchBudget)
from test_workflow import fixture


def make_revision(spec,assets):
    plan=seal_workflow(spec,assets)
    h=sha256(plan)
    out=run_workflow(plan,assets,trusted_sha256=h)
    if out["status"]!="completed":raise AssertionError(out)
    return Revision(plan,assets,out["package"],h)


class RevisionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec,cls.assets=fixture()
        cls.old=make_revision(cls.spec,cls.assets)
        data=cls.assets["appointments.csv"]
        cls.cutoff=make_revision(cls.spec,dict(cls.assets,**{"appointments.csv":
            data.replace(b"2025,18",b"2025,16").replace(b"2025,22",b"2025,24")}))
        cls.cascade=make_revision(cls.spec,dict(cls.assets,**{"appointments.csv":
            data.replace(b"2025,18",b"2025,20")}))
        cls.certificate=certify_revision(cls.old,cls.cutoff)

    def stages(self,raw):
        return {s["id"]:s for s in json.loads(raw)["stages"]}

    def test_uniform_revision_and_no_interpreter(self):
        with patch("kvz_workflow.run_contract",side_effect=AssertionError("interpreter called")):
            raw=certify_revision(self.old,self.old)
            ok=verify_revision(raw,self.old,self.old)
        self.assertTrue(ok["verified"])
        obj=json.loads(raw)
        self.assertEqual(obj["assets"],[])
        self.assertEqual(obj["before"],obj["after"])
        for stage in obj["stages"]:
            self.assertEqual(stage["changes"],{})
            self.assertTrue(stage["reuse_eligible"])
            self.assertEqual(stage["comparison"]["holds_changed"],[])

    def test_early_cutoff_distinguishes_lineage_from_claim(self):
        stages=self.stages(self.certificate)
        first=stages["original"]
        self.assertEqual(first["evaluation_changes"],["input"])
        self.assertIn("result",first["changes"])
        self.assertEqual(first["comparison"]["values_changed"],["p90"])
        for key in ("group-totals","merge"):
            s=stages[key]
            self.assertEqual(list(s["changes"]),["lineage"])
            self.assertTrue(s["reuse_eligible"])
            self.assertEqual(s["before"]["claim_sha256"],s["after"]["claim_sha256"])
            self.assertTrue(any(p["changed"] for p in s["parents"]))
            self.assertEqual(s["comparison"]["values_changed"],[])

    def test_propagating_exact_rational_changes(self):
        stages=self.stages(certify_revision(self.old,self.cascade))
        self.assertTrue(all(s["evaluation_changes"]==["input"] for s in stages.values()))
        for key,expected in (("original","1"),("group-totals","1"),("merge","1")):
            measures={m["measure"]:m for m in stages[key]["comparison"]["measures"]}
            self.assertEqual(measures["mean"]["values"]["2025"]["delta"],expected)
        self.assertEqual(stages["merge"]["comparison"]["measures"][1]["values"]["2025"]["delta"],"2")

    def test_new_and_deleted_stage_and_policy(self):
        spec=copy.deepcopy(self.spec)
        extra=copy.deepcopy(spec["stages"][0]);extra["id"]="alternate"
        spec["stages"].append(extra)
        spec["stages"][1]["contract"]["limits"]["max_work"]+=1
        spec["limits"]["timeout_ms"]+=10
        new=make_revision(spec,self.assets)
        obj=json.loads(certify_revision(self.old,new))
        self.assertEqual(obj["workflow_limits"],
            [{"path":"/timeout_ms","op":"replaced","before":30000,"after":30010}])
        stages={s["id"]:s for s in obj["stages"]}
        self.assertEqual(stages["alternate"]["presence"],"added")
        self.assertEqual(stages["alternate"]["comparison"]["reason"],"stage_added")
        self.assertEqual(stages["group-totals"]["evaluation_changes"],["contract"])
        s=self.stages(certify_revision(new,self.old))["alternate"]
        self.assertEqual(s["presence"],"removed")
        self.assertIsNone(s["after"])

    def test_different_question_forbids_comparing_holds(self):
        spec=copy.deepcopy(self.spec)
        spec["stages"][-1]["contract"]["ensures"][0]["value"]=False
        changed=dict(self.assets,**{"workflow_merge.kvz":
             self.assets["workflow_merge.kvz"].replace(b"below",b"above")})
        new=make_revision(spec,changed)
        stage=self.stages(certify_revision(self.old,new))["merge"]
        self.assertEqual(stage["comparison"],dict(comparable=False,reason="query_identity_changed",
                                             changed_fields=["operator"]))
        self.assertEqual(stage["evaluation_changes"],["program","contract"])
        self.assertIn("query",stage["changes"])

    def test_same_query_measure_added_and_changed_trial(self):
        changed=dict(self.assets,**{"ask.kvz":
            self.assets["ask.kvz"].replace(b"mean, median, p90",b"mean, median, p90, max")
            .replace(b"up to 10",b"up to 11")})
        new=make_revision(self.spec,changed)
        s=self.stages(certify_revision(self.old,new))["original"]
        self.assertTrue(s["comparison"]["comparable"])
        self.assertEqual(s["comparison"]["added_measures"],["max"])
        self.assertFalse(s["comparison"]["trial_comparable"])
        self.assertTrue(all("trial_minimum" not in m for m in s["comparison"]["measures"]))
        self.assertIn("query",s["changes"])

    def test_actual_truth_transition(self):
        # Final comparison alone allows a real claim reversal without changing
        # the query identity or attempting to feed a failed release condition.
        spec=copy.deepcopy(self.spec)
        spec["stages"]=[spec["stages"][0]]
        spec["stages"][0]["contract"]["ensures"]=[]
        assets={k:self.assets[k] for k in ("appointments.csv","ask.kvz")}
        a=make_revision(spec,assets)
        data=assets["appointments.csv"].replace(b"2026,8",b"2026,80")
        b=make_revision(spec,dict(assets,**{"appointments.csv":data}))
        s=self.stages(certify_revision(a,b))["original"]["comparison"]
        self.assertIn("mean",s["holds_changed"])
        self.assertTrue(s["comparable"])
        mean=next(m for m in s["measures"] if m["measure"]=="mean")
        self.assertEqual(mean["values"]["2026"]["delta"],"18")
        self.assertEqual((mean["holds_before"],mean["holds_after"]),(True,False))

    def test_forgery_approval_and_reordering(self):
        for mode in ("delta","lineage","omit","order","fake_claim","extra"):
            obj=json.loads(self.certificate)
            if mode=="delta":obj["stages"][-1]["comparison"]["measures"][0]["values"]["2025"]["delta"]="999"
            elif mode=="lineage":obj["stages"][0]["parents"][0]["after"]="0"*64
            elif mode=="omit":obj["stages"].pop()
            elif mode=="order":obj["stages"].reverse()
            elif mode=="fake_claim":obj["stages"][0]["before"]["claim_sha256"]="0"*64
            else:obj["unverified"]=True
            with self.subTest(mode=mode),self.assertRaisesRegex(RevisionDenied,"revision_certificate_mismatch"):
                verify_revision(canonical(obj),self.old,self.cutoff)
        for side in ("before","after"):
            forged=Revision(self.old.plan,self.old.assets,self.old.package+b"\n",self.old.trusted_sha256)
            with self.assertRaises(RevisionDenied) as cm:
                certify_revision(forged if side=="before" else self.old,
                                 forged if side=="after" else self.old)
            self.assertEqual((cm.exception.side,cm.exception.code),(side,"workflow_package_mismatch"))
        invalid=Revision(self.cutoff.plan,self.cutoff.assets,self.cutoff.package,"0"*64)
        with self.assertRaisesRegex(RevisionDenied,"after:workflow_approval_mismatch"):
            certify_revision(self.old,invalid)
        with self.assertRaisesRegex(RevisionDenied,"revision_certificate_mismatch"):
            verify_revision(self.certificate+b"\n",self.old,self.cutoff)

    def test_cancellation_size_and_patch_limits(self):
        event=threading.Event();event.set()
        with self.assertRaisesRegex(RevisionDenied,"cancelled"):
            certify_revision(self.old,self.cutoff,cancel_event=event)
        for name in ("MAX_PATCHES","MAX_CERTIFICATE"):
            with patch("kvz_revision."+name,1),self.assertRaisesRegex(RevisionDenied,"revision_patch_limit"):
                certify_revision(self.old,self.cutoff)
        with self.assertRaisesRegex(RevisionDenied,"invalid_revision_timeout"):
            certify_revision(self.old,self.cutoff,timeout_ms=True)

    def test_json_pointer_types_and_order(self):
        class Check:
            def check(self):pass
        diffs=_patch({"a/b~":True,"arr":[1,True],"none":None},
                     {"a/b~":1,"arr":[True,1],"added":None},_PatchBudget(Check()))
        self.assertEqual([p["path"] for p in diffs],["/a~1b~0","/added","/arr","/none"])
        self.assertEqual([p["op"] for p in diffs],["replaced","added","replaced","removed"])

    def test_cli_exclusive_output_and_verifier(self):
        with TemporaryDirectory() as f:
            root=Path(f);args=[]
            for side,revision in (("before",self.old),("after",self.cutoff)):
                plan=root/(side+".plan");plan.write_bytes(revision.plan)
                package=root/(side+".package");package.write_bytes(revision.package)
                args+=["--"+side+"-plan",str(plan),"--"+side+"-package",str(package),
                       "--"+side+"-trust-sha256",revision.trusted_sha256]
                for name,raw in revision.assets.items():
                    p=root/(side+"-"+name);p.write_bytes(raw)
                    args+=["--"+side+"-bind",name+"="+str(p)]
            out=root/"change.json"
            cli=[sys.executable,"-B","kvz_revision.py"]
            run=subprocess.run(cli+["certify",*args,"--out",str(out)],capture_output=True,text=True)
            self.assertEqual(run.returncode,0,run.stderr)
            self.assertEqual(out.read_bytes(),self.certificate)
            verify=subprocess.run(cli+["verify",*args,str(out)],capture_output=True,text=True)
            self.assertEqual(verify.returncode,0,verify.stderr)
            self.assertTrue(json.loads(verify.stdout)["verified"])
            self.assertEqual(subprocess.run(cli+["certify",*args,"--out",str(out)],
                                       capture_output=True).returncode,2)


if __name__=="__main__":
    unittest.main()
