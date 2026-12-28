import itertools
import json
import subprocess
import sys
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path
from threading import Event

from kvz_capabilities import canonical,sha256
from kvz_integer_verify import seal_integer,approved,OptimizationDenied
from kvz_constraint import solve_constraints
from kvz_constraint_verify import verify_constraints
from kvz_multi import solve_multi
from kvz_multi_verify import CutModel,integer_form,verify_multi
from test_integer import random_model,reference,fixture


def triangle(free=6, upper=1000000, demand="2"):
    variables=[dict(id=f"a-free{i:02d}",kind="integer",lower=0,upper=upper,cost="0",effects={"demand":"0"})
               for i in range(free)]
    variables += [dict(id=k,kind="binary",lower=0,upper=1,cost="0",effects={"demand":"1"}) for k in ("x","y","z")]
    return dict(variables=variables,
                scenarios=[dict(id="demand",baseline="0",weight="1",floor=demand,require_positive=False)],
                constraints=[dict(id=k,coefficients={k[0]:"1",k[1]:"1"},min=None,max="1") for k in ("xy","xz","yz")],
                budget="0",limits=dict(timeout_ms=120000,max_nodes=20000,max_proof_bytes=1000000))


def run(m):
    plan=seal_integer(m);trust=sha256(plan)
    proof=solve_multi(plan,trusted_sha256=trust)
    return plan,proof,verify_multi(proof,plan,trusted_sha256=trust)


class MultiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan,cls.raw,cls.result=run(triangle())
        cls.op,cls.oraw,cls.opt=run(triangle(free=0,demand="0"))

    def test_triangle_rounding_and_nested_conflict(self):
        result=self.result
        self.assertEqual(result["status"],"infeasible")
        self.assertEqual(result["summary"]["assignments"],8*1000001**6)
        self.assertEqual(result["summary"]["proof_nodes"],1)
        self.assertEqual(result["summary"]["derived_cuts"],2)
        self.assertEqual(result["core"]["rows"],["constraint:xy:upper","constraint:xz:upper","constraint:yz:upper","floor:demand"])
        c1,c2=result["cuts"]
        self.assertEqual(c1["coefficients"],{"x":"1","y":"1","z":"1"})
        self.assertEqual(c1["upper"],"1")
        self.assertEqual([s["multiplier"] for s in c1["sources"]],["1/2"]*3)
        self.assertEqual(c2["coefficients"],{})
        self.assertEqual(c2["upper"],"-1")
        self.assertIn(c1["id"],[s["row"] for s in c2["sources"]])
        for row,witness in result["core"]["removal_witnesses"].items():
            x,y,z=(witness[k] for k in ("x","y","z"))
            satisfied={"constraint:xy:upper":x+y<=1,"constraint:xz:upper":x+z<=1,"constraint:yz:upper":y+z<=1,"floor:demand":x+y+z>=2}
            self.assertEqual([k for k,v in satisfied.items() if not v],[row])

    def test_optimal_cut_bound(self):
        self.assertEqual(self.opt["winner"]["maximin"],"1")
        self.assertEqual(self.opt["winner"]["values"],{"x":0,"y":0,"z":1})
        self.assertTrue(any(c["coefficients"]=={"x":"1","y":"1","z":"1"} and c["upper"]=="1" for c in self.opt["cuts"]))
        plan=seal_integer(triangle(free=0,demand="0"))
        old=solve_constraints(plan,trusted_sha256=sha256(plan))
        self.assertEqual(verify_constraints(old,plan,trusted_sha256=sha256(plan))["winner"],self.opt["winner"])

    def test_exhaustive_models_and_cut_validity(self):
        for seed in range(64):
            with self.subTest(seed=seed):
                spec=random_model(seed)
                plan,raw,result=run(spec)
                expected=[(score,x) for x,_,score,ok in reference(spec) if ok]
                if expected:
                    self.assertEqual(tuple(result["winner"]["values"].values()),max(expected)[1])
                else:
                    self.assertEqual(result["status"],"infeasible")
                m=CutModel(approved(plan,sha256(plan)))
                for cut in result["cuts"]:m.add_cut(cut)
                domain=list(itertools.product(*(range(lo,hi+1) for lo,hi in m.initial)))
                for name in m.cut_ids:
                    for x in domain:
                        if all(m.holds(k,x) for k in m.support[name]):
                            self.assertTrue(m.holds(name,x))
                if not expected:
                    rows=result["core"]["rows"]
                    self.assertFalse(any(all(m.holds(k,x) for k in rows) for x in domain))
                    for row in rows:
                        self.assertTrue(any(all(m.holds(k,x) for k in rows if k!=row) for x in domain))

    def test_exact_integer_normalization(self):
        f=Fraction
        self.assertEqual(integer_form((f(2,3),f(-4,3)),f(5,3)),((1,-2),2))
        self.assertEqual(integer_form((f(2,3),f(-4,3)),f(4,3),True),((1,-2),1))
        self.assertEqual(integer_form((f(2),f(4)),f(-1)),((1,2),-1))
        self.assertEqual(integer_form((f(0),f(0)),f(-1,2)),((0,0),-1))
        self.assertIsNone(integer_form((f(1,2**513),f(1)),f(0)))

    def test_tampering_and_dependency_isolation(self):
        def rejects(change,optimal=False):
            plan,raw=(self.op,self.oraw) if optimal else (self.plan,self.raw)
            c=json.loads(raw);change(c)
            with self.assertRaises(OptimizationDenied):
                verify_multi(canonical(c),plan,trusted_sha256=sha256(plan))
        rejects(lambda c:c["cuts"][0].update(upper="0"))
        rejects(lambda c:c["cuts"][0]["sources"][0].update(multiplier="-1/2"))
        rejects(lambda c:c["cuts"][0]["sources"][0].update(multiplier="0"))
        rejects(lambda c:c["cuts"][0]["sources"][0].update(multiplier="2/4"))
        rejects(lambda c:c["cuts"][0]["sources"][0].update(row="cut:001"))
        rejects(lambda c:c["cuts"][0]["coefficients"].update(x="2"))
        rejects(lambda c:c["cuts"].pop(0))
        rejects(lambda c:c["cuts"].reverse())
        rejects(lambda c:c["core"]["rows"].remove("floor:demand"))
        rejects(lambda c:c["proof"][0].update(row="cut:000"))
        rejects(lambda c:c["summary"].update(certificate_nodes=0))
        rejects(lambda c:c["winner"]["values"].update(x=1),True)
        # Remove a core row and its witness but retain a dependent cut.
        def leak(c):
            c["core"]["rows"].remove("floor:demand")
            del c["core"]["removal_witnesses"]["floor:demand"]
        rejects(leak)

    def test_limits_and_determinism(self):
        self.assertEqual(solve_multi(self.plan,trusted_sha256=sha256(self.plan)),self.raw)
        for key,value in (("max_nodes",1),("max_proof_bytes",20)):
            m=triangle();m["limits"][key]=value
            plan=seal_integer(m)
            with self.assertRaises(OptimizationDenied):solve_multi(plan,trusted_sha256=sha256(plan))
        event=Event();event.set()
        for fn,args in ((solve_multi,(self.plan,)),(verify_multi,(self.raw,self.plan))):
            with self.assertRaisesRegex(OptimizationDenied,"cancelled"):fn(*args,trusted_sha256=sha256(self.plan),cancel_event=event)
        with self.assertRaises(OptimizationDenied):verify_multi(self.raw,self.plan,trusted_sha256="0"*64)

    def test_pair_elimination_and_rational_strict(self):
        m=triangle(free=0,demand="-100")
        m["constraints"]=[dict(id="low",coefficients={"x":"1/2","y":"1/2"},min="3/4",max=None),
                          dict(id="high",coefficients={"x":"1","y":"1"},min=None,max="1")]
        _,_,r=run(m)
        self.assertEqual(r["status"],"infeasible")
        self.assertEqual(r["core"]["rows"],["constraint:high:upper","constraint:low:lower"])
        self.assertTrue(any(not c["coefficients"] and int(c["upper"])<0 for c in r["cuts"]))

    def test_independent_cli(self):
        with tempfile.TemporaryDirectory() as folder:
            a=Path(folder)/"plan";b=Path(folder)/"proof"
            a.write_bytes(self.plan);b.write_bytes(self.raw)
            p=subprocess.run([sys.executable,"-B","-m","kvz_multi_verify",str(a),str(b),"--trust-sha256",sha256(self.plan)],capture_output=True,text=True,check=True)
            self.assertEqual(json.loads(p.stdout),self.result)
            subprocess.run([sys.executable,"-B","-c","import sys,kvz_multi_verify; assert not {'kvz_multi','kvz_constraint','kvz_integer','kivrenza'} & sys.modules.keys()"],check=True)
            p=subprocess.run([sys.executable,"-B","-m","kvz_multi","solve",str(a),"--trust-sha256",sha256(self.plan),"--out",str(b)],capture_output=True,text=True)
            self.assertNotEqual(p.returncode,0)
            self.assertEqual(b.read_bytes(),self.raw)


if __name__=="__main__":unittest.main()
