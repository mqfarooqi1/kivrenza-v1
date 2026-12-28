import itertools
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
from kvz_decompose import solve_decomposition
from kvz_decompose_verify import verify_decomposition,decompose,Point,dominates
from test_integer import random_model,reference


def allocation(groups=12, budget=None, extra=0):
    variables=[]
    for i in range(groups):
        variables.extend([dict(id=f"a{i:02d}",kind="binary",lower=0,upper=1,cost="1",effects={"normal":"2","stress":"0"}),
                          dict(id=f"b{i:02d}",kind="binary",lower=0,upper=1,cost="1",effects={"normal":"0","stress":"2"})])
    for i in range(extra):
        variables.append(dict(id=f"c{i:02d}",kind="integer",lower=0,upper=1000000,cost="0",effects={"normal":"1/1000000","stress":"1/1000000"}))
    return dict(variables=variables,
                scenarios=[dict(id="normal",baseline="0",weight="1/2",floor="0",require_positive=False),
                           dict(id="stress",baseline="0",weight="1/2",floor="0",require_positive=False)],
                constraints=[dict(id=f"r{i:02d}",coefficients={f"a{i:02d}":"1",f"b{i:02d}":"1"},min=None,max="1") for i in range(groups)],
                budget=str(groups if budget is None else budget),limits=dict(timeout_ms=120000,max_nodes=20000,max_proof_bytes=1000000))


def run(m):
    a=seal_integer(m);t=sha256(a)
    raw=solve_decomposition(a,trusted_sha256=t)
    return a,raw,verify_decomposition(raw,a,trusted_sha256=t)


class DecompositionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan,cls.raw,cls.result=run(allocation())

    def test_global_balance_and_interleaved_order(self):
        r=self.result
        self.assertEqual(r["status"],"optimal")
        self.assertEqual(r["winner"]["maximin"],"12")
        self.assertEqual(r["winner"]["cost"],"12")
        self.assertEqual(r["summary"]["components"],12)
        self.assertEqual(r["summary"]["assignments"],2**24)
        self.assertLess(r["summary"]["work_records"],2000)
        for i in range(12):
            self.assertEqual(r["winner"]["values"][f"a{i:02d}"],int(i>=6))
            self.assertEqual(r["winner"]["values"][f"b{i:02d}"],int(i<6))

    def test_large_integer_components(self):
        _,_,r=run(allocation(extra=8))
        self.assertEqual(r["summary"]["components"],20)
        self.assertEqual(r["summary"]["assignments"],2**24*1000001**8)
        self.assertEqual(r["winner"]["maximin"],"20")
        self.assertTrue(all(r["winner"]["values"][f"c{i:02d}"]==1000000 for i in range(8)))

    def test_budget_and_global_infeasibility(self):
        m=allocation(groups=4,budget=3)
        _,_,r=run(m)
        self.assertEqual(r["winner"]["maximin"],"2")
        self.assertEqual(r["winner"]["cost"],"3")
        self.assertTrue(any(s["over_budget"] for s in r["summary"]["composition_stats"]))
        for s in m["scenarios"]:s["floor"]="4"
        self.assertEqual(run(m)[2]["status"],"infeasible")

    def test_constant_and_coupling_rows(self):
        m=allocation(groups=2)
        m["constraints"].append(dict(id="bridge",coefficients={"a00":"1","b01":"-1"},min="0",max=None))
        a=seal_integer(m);model=ExactIntegerModel(approved(a,sha256(a)))
        self.assertEqual(len(decompose(model)),1)
        self.assertEqual(run(m)[2]["status"],"optimal")
        m["constraints"].append(dict(id="impossible",coefficients={},min="1",max=None))
        self.assertEqual(run(m)[2]["status"],"infeasible")

    def test_zero_weight_tie_safety(self):
        # Improving a zero-weight world alone may leave maximin unchanged.
        a=Point((1,),(F(0),F(2)),F(0),F(0))
        b=Point((0,),(F(0),F(1)),F(0),F(0))
        self.assertFalse(dominates(a,b))
        self.assertFalse(dominates(b,a))
        # A strict expectation gain, or strictly lower cost, settles any tie.
        self.assertTrue(dominates(Point((1,),(F(1),F(2)),F(0),F(1)),b))
        self.assertTrue(dominates(Point((1,),(F(0),F(2)),F(0),F(0)),Point((0,),(F(0),F(1)),F(1),F(0))))

    def test_exhaustive_random_models(self):
        for seed in range(96):
            with self.subTest(seed=seed):
                m=random_model(seed)
                if seed%2==0:
                    # Force independent signed-resource components.
                    for c in m["constraints"]:
                        c["coefficients"]={k:v for i,(k,v) in enumerate(c["coefficients"].items()) if i%2==seed%4//2}
                if seed%7==0:
                    m["scenarios"][0]["weight"]="0";m["scenarios"][1]["weight"]="1"
                _,_,r=run(m)
                expected=[(score,x) for x,_,score,ok in reference(m) if ok]
                if expected:
                    self.assertEqual(r["status"],"optimal")
                    self.assertEqual(tuple(r["winner"]["values"].values()),max(expected)[1])
                else:self.assertEqual(r["status"],"infeasible")

    def test_tampering(self):
        def rejects(fn):
            c=json.loads(self.raw);fn(c)
            with self.assertRaises(OptimizationDenied):
                verify_decomposition(canonical(c),self.plan,trusted_sha256=sha256(self.plan))
        rejects(lambda c:c["components"][0]["variables"].reverse())
        rejects(lambda c:c["components"][0]["proof"].pop())
        rejects(lambda c:next(n for n in c["components"][0]["proof"] if n["kind"]=="cover").update(witness=999))
        rejects(lambda c:c["components"][0]["frontier"].append([1,1]))
        rejects(lambda c:c["stages"][0]["coverage"].pop())
        rejects(lambda c:c["stages"][0]["coverage"].__setitem__(0,-1))
        rejects(lambda c:c["stages"][1]["frontier"].pop())
        rejects(lambda c:c["stages"][1]["frontier"].append([1,1,1,1]))
        rejects(lambda c:c["winner"]["values"].update(a00=1))
        rejects(lambda c:c["summary"].update(components=99))
        rejects(lambda c:c["stages"].reverse())

    def test_limits_determinism_and_trust(self):
        self.assertEqual(solve_decomposition(self.plan,trusted_sha256=sha256(self.plan)),self.raw)
        for key,value in (("max_nodes",1),("max_proof_bytes",20)):
            m=allocation();m["limits"][key]=value;a=seal_integer(m)
            with self.assertRaises(OptimizationDenied):solve_decomposition(a,trusted_sha256=sha256(a))
        m=allocation(groups=1)
        m["constraints"]=[]
        m["variables"]=[dict(id="tradeoff",kind="integer",lower=0,upper=1000,cost="1",effects={"normal":"1","stress":"1"})]
        m["budget"]="1000";a=seal_integer(m)
        with self.assertRaisesRegex(OptimizationDenied,"decomposition_frontier_limit"):
            solve_decomposition(a,trusted_sha256=sha256(a))
        event=Event();event.set()
        for fn,args in ((solve_decomposition,(self.plan,)),(verify_decomposition,(self.raw,self.plan))):
            with self.assertRaisesRegex(OptimizationDenied,"cancelled"):fn(*args,trusted_sha256=sha256(self.plan),cancel_event=event)
        with self.assertRaises(OptimizationDenied):verify_decomposition(self.raw,self.plan,trusted_sha256="0"*64)

    def test_standalone_checker_cli(self):
        with tempfile.TemporaryDirectory() as folder:
            a=Path(folder)/"plan";b=Path(folder)/"proof"
            a.write_bytes(self.plan);b.write_bytes(self.raw)
            p=subprocess.run([sys.executable,"-B","-m","kvz_decompose_verify",str(a),str(b),"--trust-sha256",sha256(self.plan)],capture_output=True,text=True,check=True)
            self.assertEqual(json.loads(p.stdout),self.result)
            subprocess.run([sys.executable,"-B","-c","import sys,kvz_decompose_verify; assert not {'kvz_decompose','kvz_multi','kvz_constraint','kvz_integer','kivrenza'} & sys.modules.keys()"],check=True)
            p=subprocess.run([sys.executable,"-B","-m","kvz_decompose","solve",str(a),"--trust-sha256",sha256(self.plan),"--out",str(b)],capture_output=True,text=True)
            self.assertNotEqual(p.returncode,0)
            self.assertEqual(b.read_bytes(),self.raw)


if __name__=="__main__":unittest.main()
