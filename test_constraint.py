import itertools
import json
import subprocess
import sys
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path
from threading import Event

from kvz_capabilities import sha256, canonical
from kvz_integer_verify import seal_integer, approved, OptimizationDenied
from kvz_constraint import solve_constraints
from kvz_constraint_verify import ConstraintModel, verify_constraints
from test_integer import fixture, random_model, reference


def conflict_fixture():
    return dict(variables=[
            dict(id="enable",kind="binary",lower=0,upper=1,cost="1",effects={"demand":"0"}),
            dict(id="quantity",kind="integer",lower=0,upper=1000000,cost="1",effects={"demand":"1/2"})],
        scenarios=[dict(id="demand",baseline="-5/2",weight="1",floor="-100",require_positive=True)],
        constraints=[dict(id="activation",coefficients={"quantity":"1","enable":"-1000000"},min=None,max="0"),
                     dict(id="redundant",coefficients={"quantity":"1"},min="0",max="1000000")],
        budget="6",limits=dict(timeout_ms=120000,max_nodes=20000,max_proof_bytes=1000000))


def run(spec):
    a=seal_integer(spec); trust=sha256(a)
    raw=solve_constraints(a,trusted_sha256=trust)
    return a,raw,verify_constraints(raw,a,trusted_sha256=trust)


class ConstraintTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan,cls.raw,cls.result=run(conflict_fixture())
        cls.opt_plan,cls.opt_raw,cls.opt_result=run(fixture())

    def test_irreducible_explanation(self):
        result=self.result
        self.assertEqual(result["status"],"infeasible")
        self.assertEqual(result["core"]["rows"],["budget","constraint:activation:upper","positive:demand"])
        w=result["core"]["removal_witnesses"]
        for row,x in w.items():
            self.assertEqual(set(x),{"enable","quantity"})
            e,q=x["enable"],x["quantity"]
            holds={"budget":e+q<=6,"constraint:activation:upper":q<=1000000*e,"positive:demand":q>5}
            self.assertEqual([r for r,v in holds.items() if not v],[row])
        self.assertEqual(result["summary"]["assignments"],2000002)
        self.assertEqual(result["summary"]["explicit_leaves"],0)

    def test_optimal_propagation(self):
        self.assertEqual(self.opt_result["winner"]["maximin"],"119")
        self.assertEqual(self.opt_result["winner"]["cost"],"12")
        self.assertEqual(self.opt_result["summary"]["proof_nodes"],79)
        self.assertGreater(self.opt_result["summary"]["excluded_by_propagation"],10**12)
        self.assertIsNone(self.opt_result["core"])

    def test_exhaustive_random_models(self):
        n_opt=n_unsat=0
        for seed in range(64):
            with self.subTest(seed=seed):
                spec=random_model(seed)
                plan,raw,result=run(spec)
                expected=[(score,x) for x,_,score,ok in reference(spec) if ok]
                if expected:
                    n_opt+=1
                    self.assertEqual(tuple(result["winner"]["values"].values()),max(expected)[1])
                else:
                    n_unsat+=1
                    self.assertEqual(result["status"],"infeasible")
                    model=ConstraintModel(approved(plan,sha256(plan)))
                    rows=result["core"]["rows"]
                    domain=list(itertools.product(*(range(lo,hi+1) for lo,hi in model.initial)))
                    self.assertFalse(any(all(model.holds(k,x) for k in rows) for x in domain))
                    for row in rows:
                        self.assertTrue(any(all(model.holds(k,x) for k in rows if k!=row) for x in domain))
        self.assertGreater(n_opt,0);self.assertGreater(n_unsat,0)

    def test_exact_signed_strict_bounds(self):
        m=conflict_fixture()
        m["variables"][0]["effects"]["demand"]="0"
        m["variables"][1]["effects"]["demand"]="-2/3"
        m["scenarios"][0].update(baseline="5/3",floor="-100")
        model=ConstraintModel(approved(seal_integer(m),sha256(seal_integer(m))))
        self.assertEqual(model.tightened(model.initial,"positive:demand",1),(0,2))
        m["scenarios"][0]["baseline"]="4/3"
        model=ConstraintModel(approved(seal_integer(m),sha256(seal_integer(m))))
        self.assertEqual(model.tightened(model.initial,"positive:demand",1),(0,1))
        m=conflict_fixture()
        model=ConstraintModel(approved(seal_integer(m),sha256(seal_integer(m))))
        self.assertEqual(model.tightened(model.initial,"positive:demand",1),(6,1000000))

    def test_tamper_rejected(self):
        def rejects(change,optimal=False):
            plan,raw=(self.opt_plan,self.opt_raw) if optimal else (self.plan,self.raw)
            c=json.loads(raw);change(c)
            with self.assertRaises(OptimizationDenied):
                verify_constraints(canonical(c),plan,trusted_sha256=sha256(plan))
        rejects(lambda c:next(n for n in c["proof"] if n["kind"]=="tighten").update(upper=0))
        rejects(lambda c:next(n for n in c["proof"] if n["kind"]=="conflict").update(row="floor:demand"))
        rejects(lambda c:c["core"]["rows"].pop())
        rejects(lambda c:c["core"]["removal_witnesses"].update(budget={"enable":0,"quantity":0}))
        rejects(lambda c:c["proof"].pop())
        rejects(lambda c:c["proof"].append({"kind":"conflict","row":"budget"}))
        rejects(lambda c:c["summary"].update(assignments=0))
        rejects(lambda c:next(n for n in c["proof"] if n["kind"]=="objective")["bound"].update(expected_upper="0"),True)
        rejects(lambda c:c["winner"]["values"].update(q00=9),True)

    def test_limits_trust_cancellation(self):
        for key,value in (("max_nodes",1),("max_proof_bytes",20)):
            m=conflict_fixture();m["limits"][key]=value
            a=seal_integer(m)
            with self.assertRaises(OptimizationDenied):solve_constraints(a,trusted_sha256=sha256(a))
        with self.assertRaises(OptimizationDenied):solve_constraints(self.plan,trusted_sha256="0"*64)
        event=Event();event.set()
        for fn,args in ((solve_constraints,(self.plan,)),(verify_constraints,(self.raw,self.plan))):
            with self.assertRaisesRegex(OptimizationDenied,"cancelled"):
                fn(*args,trusted_sha256=sha256(self.plan),cancel_event=event)

    def test_fixed_contradiction(self):
        m=conflict_fixture();m["variables"][1].update(upper=0)
        a,raw,result=run(m)
        self.assertEqual(result["core"]["rows"],["positive:demand"])
        self.assertEqual(result["summary"]["proof_nodes"],1)

    def test_standalone_checker(self):
        with tempfile.TemporaryDirectory() as folder:
            a=Path(folder)/"plan";b=Path(folder)/"proof"
            a.write_bytes(self.plan);b.write_bytes(self.raw)
            result=subprocess.run([sys.executable,"-B","-m","kvz_constraint_verify",str(a),str(b),"--trust-sha256",sha256(self.plan)],check=True,capture_output=True,text=True)
            self.assertEqual(json.loads(result.stdout),self.result)
            subprocess.run([sys.executable,"-B","-c","import sys,kvz_constraint_verify; assert not {'kvz_constraint','kvz_integer','kivrenza'} & sys.modules.keys()"],check=True)
            proc=subprocess.run([sys.executable,"-B","-m","kvz_constraint","solve",str(a),"--trust-sha256",sha256(self.plan),"--out",str(b)],capture_output=True,text=True)
            self.assertNotEqual(proc.returncode,0)
            self.assertEqual(b.read_bytes(),self.raw)


if __name__=="__main__":unittest.main()
