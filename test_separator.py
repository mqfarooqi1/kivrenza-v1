import json
import subprocess
import sys
import tempfile
import unittest
from fractions import Fraction as F
from pathlib import Path
from threading import Event

from kvz_capabilities import canonical,sha256
from kvz_integer_verify import seal_integer,approved,ExactIntegerModel,OptimizationDenied
from kvz_separator import solve_separator,choose_separator
from kvz_separator_verify import verify_separator,structure
from test_integer import random_model,reference
from test_decomposition import allocation
from kvz_decompose_verify import decompose,Deadline
import time


def connected(groups=11):
    m=allocation(groups=groups)
    # Two binary hubs connect every pair. Each hub switches off the
    # attached resources but contributes its own benefit to both worlds.
    m["variables"].extend([dict(id="hub-a",kind="binary",lower=0,upper=1,cost="0",effects={"normal":"8","stress":"8"}),
                           dict(id="hub-b",kind="binary",lower=0,upper=1,cost="0",effects={"normal":"10","stress":"10"})])
    for i,c in enumerate(m["constraints"]):
        c["coefficients"]["hub-a" if i<(groups+1)//2 else "hub-b"]="1"
    m["constraints"].append(dict(id="exclusive",coefficients={"hub-a":"1","hub-b":"1"},min=None,max="1"))
    return m


def run(m):
    a=seal_integer(m);trust=sha256(a)
    raw=solve_separator(a,trusted_sha256=trust)
    return a,raw,verify_separator(raw,a,trusted_sha256=trust)


class SeparatorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan,cls.raw,cls.result=run(connected())

    def test_connected_hub_model(self):
        r=self.result
        base=ExactIntegerModel(approved(self.plan,sha256(self.plan)))
        self.assertEqual(len(decompose(base)),1)
        s=r["summary"]
        self.assertEqual(s["separator"],["hub-a","hub-b"])
        self.assertEqual(s["residual_components"],11)
        self.assertEqual(s["largest_residual_component"],2)
        self.assertEqual(s["boundary_cases"],4)
        self.assertEqual(s["excluded_cases"],1)
        self.assertEqual(s["conditional_proofs"],22)
        self.assertEqual(s["context_uses"],33)
        self.assertEqual(s["reused_contexts"],11)
        self.assertEqual(s["assignments"],2**24)
        self.assertEqual(r["winner"]["maximin"],"16")
        self.assertEqual(r["winner"]["cost"],"6")
        self.assertEqual(r["winner"]["values"]["hub-a"],0)
        self.assertEqual(r["winner"]["values"]["hub-b"],1)

    def test_signed_rational_conditioning(self):
        m=connected(groups=4)
        # Attach a lower bound rather than a symmetric upper cap.
        m["constraints"][0].update(coefficients={"a00":"1/2","b00":"1","hub-a":"-3/2"},min="-1/2",max="1")
        a,raw,r=run(m)
        ref=[(score,x) for x,_,score,ok in reference(m) if ok]
        self.assertEqual(tuple(r["winner"]["values"].values()),max(ref)[1])
        base=ExactIntegerModel(approved(a,sha256(a)))
        indexes=tuple(base.names.index(k) for k in ("hub-a","hub-b"))
        parts,_=structure(base,indexes)
        p=next(p for p in parts if "a00" in p.names)
        self.assertEqual(p.interface,("hub-a",))
        self.assertEqual(p.condition((1,)).rows["constraint:r00:upper"][1],F(5,2))

    def test_budget_boundary_exclusion(self):
        m=connected(groups=6)
        for v in m["variables"]:
            if v["id"]=="hub-b":v["cost"]="100"
        _,raw,r=run(m)
        self.assertEqual(r["summary"]["excluded_cases"],2)
        self.assertTrue(any(c.get("reason")=="budget" for c in json.loads(raw)["cases"]))
        self.assertEqual(r["winner"]["values"]["hub-b"],0)

    def test_boundary_only_and_global_infeasible(self):
        m=connected(groups=3)
        # An impossible constant row applies to every boundary assignment.
        m["constraints"].append(dict(id="constant",coefficients={},min="1",max=None))
        _,_,r=run(m)
        self.assertEqual(r["status"],"infeasible")
        self.assertEqual(r["summary"]["conditional_proofs"],0)
        self.assertEqual(r["summary"]["boundary_cases"],r["summary"]["excluded_cases"])
        m=connected(groups=3)
        for s in m["scenarios"]:s["floor"]="100"
        self.assertEqual(run(m)[2]["status"],"infeasible")

    def test_independent_fallback_and_large_interface_limit(self):
        _,_,r=run(allocation(groups=4))
        self.assertEqual(r["summary"]["separator"],[])
        self.assertEqual(r["summary"]["boundary_cases"],1)
        self.assertEqual(r["winner"]["maximin"],"4")
        m=connected(groups=3)
        for v in m["variables"]:
            if v["id"].startswith("hub"):
                v["kind"]="integer";v["upper"]=100
        a=seal_integer(m);base=ExactIntegerModel(approved(a,sha256(a)))
        s=choose_separator(base,Deadline(time.monotonic(),10000,None))
        self.assertFalse(any(base.names[i].startswith("hub") for i in s))

    def test_exhaustive_random_models(self):
        for seed in range(96):
            with self.subTest(seed=seed):
                m=random_model(seed)
                if seed%5==0:
                    m["scenarios"][0]["weight"]="0";m["scenarios"][1]["weight"]="1"
                _,_,r=run(m)
                expected=[(score,x) for x,_,score,ok in reference(m) if ok]
                if expected:
                    self.assertEqual(r["status"],"optimal")
                    self.assertEqual(tuple(r["winner"]["values"].values()),max(expected)[1])
                else:self.assertEqual(r["status"],"infeasible")
        for n in (2,3,4,5):
            m=connected(groups=n);_,_,r=run(m)
            expected=[(score,x) for x,_,score,ok in reference(m) if ok]
            self.assertEqual(tuple(r["winner"]["values"].values()),max(expected)[1])

    def test_tamper_rejection(self):
        def rejects(change):
            c=json.loads(self.raw);change(c)
            with self.assertRaises(OptimizationDenied):
                verify_separator(canonical(c),self.plan,trusted_sha256=sha256(self.plan))
        rejects(lambda c:c["separator"].reverse())
        rejects(lambda c:c["separator"].pop())
        rejects(lambda c:c["cases"].pop())
        rejects(lambda c:c["cases"].reverse())
        rejects(lambda c:c["cases"][0]["boundary"].__setitem__(0,False))
        rejects(lambda c:c["cases"][-1].update(row="constraint:r00:upper"))
        rejects(lambda c:c["components"][0]["interface"].clear())
        rejects(lambda c:c["components"][0]["contexts"].append(c["components"][0]["contexts"][0]))
        rejects(lambda c:c["components"][0]["contexts"][0]["values"].__setitem__(0,1))
        rejects(lambda c:c["cases"][0]["contexts"].__setitem__(0,1-c["cases"][0]["contexts"][0]))
        rejects(lambda c:c["components"][0]["contexts"][0]["certificate"]["proof"].pop())
        rejects(lambda c:c["cases"][0]["stages"][0]["coverage"].pop())
        rejects(lambda c:c["summary"].update(reused_contexts=0))
        rejects(lambda c:c["winner"]["values"].update(**{"hub-a":1}))

    def test_limits_cancellation_trust_determinism(self):
        self.assertEqual(solve_separator(self.plan,trusted_sha256=sha256(self.plan)),self.raw)
        for key,value in (("max_nodes",1),("max_proof_bytes",20)):
            m=connected(groups=4);m["limits"][key]=value;a=seal_integer(m)
            with self.assertRaises(OptimizationDenied):solve_separator(a,trusted_sha256=sha256(a))
        e=Event();e.set()
        for fn,args in ((solve_separator,(self.plan,)),(verify_separator,(self.raw,self.plan))):
            with self.assertRaisesRegex(OptimizationDenied,"cancelled"):fn(*args,trusted_sha256=sha256(self.plan),cancel_event=e)
        with self.assertRaises(OptimizationDenied):verify_separator(self.raw,self.plan,trusted_sha256="0"*64)

    def test_independent_cli(self):
        with tempfile.TemporaryDirectory() as folder:
            a=Path(folder)/"plan";b=Path(folder)/"proof";a.write_bytes(self.plan);b.write_bytes(self.raw)
            p=subprocess.run([sys.executable,"-B","-m","kvz_separator_verify",str(a),str(b),"--trust-sha256",sha256(self.plan)],capture_output=True,text=True,check=True)
            self.assertEqual(json.loads(p.stdout),self.result)
            subprocess.run([sys.executable,"-B","-c","import sys,kvz_separator_verify; assert not {'kvz_separator','kvz_decompose','kvz_multi','kvz_constraint','kivrenza'} & sys.modules.keys()"],check=True)
            p=subprocess.run([sys.executable,"-B","-m","kvz_separator","solve",str(a),"--trust-sha256",sha256(self.plan),"--out",str(b)],capture_output=True,text=True)
            self.assertNotEqual(p.returncode,0);self.assertEqual(b.read_bytes(),self.raw)


if __name__=="__main__":unittest.main()
