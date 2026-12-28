import unittest
import itertools
import json
import random
from fractions import Fraction as F
from threading import Event
from copy import deepcopy
from pathlib import Path
import subprocess
import sys
import tempfile

from kvz_capabilities import canonical, sha256
from kvz_integer import solve_integer
from kvz_integer_verify import seal_integer, verify_integer, ExactIntegerModel, approved, OptimizationDenied


def fixture():
    return dict(
        variables=[dict(id="a-enable", kind="binary", lower=0, upper=1, cost="2", effects={"normal":"0","stress":"0"})]+[
            dict(id=f"q{i:02d}", kind="integer", lower=0, upper=10, cost="1",
                 effects={"normal":str(2*(12-i)), "stress":str(12-i)}) for i in range(12)],
        scenarios=[dict(id="normal", baseline="0", weight="3/4", floor="0", require_positive=False),
                   dict(id="stress", baseline="-1", weight="1/4", floor="0", require_positive=False)],
        constraints=[dict(id="setup", coefficients={"a-enable":"-10","q00":"1"}, min=None, max="0"),
                     dict(id="capacity", coefficients={f"q{i:02d}":"1" for i in range(12)}, min=None, max="10")],
        budget="1000", limits=dict(timeout_ms=120000, max_nodes=20000, max_proof_bytes=1000000))


def random_model(seed):
    rng = random.Random(seed)
    def q(a,b): return str(F(rng.randint(a,b), rng.choice((1,2,3))))
    m = fixture()
    m["variables"] = [dict(id=f"x{i}", kind="integer" if i else "binary", lower=rng.randint(0,1),
                           upper=1 if i == 0 else rng.randint(1,3), cost=q(0,4),
                           effects={s:q(-4,6) for s in ("normal","stress")}) for i in range(4)]
    for s in m["scenarios"]:
        s.update(baseline=q(-2,3), floor=q(-4,2), require_positive=bool(rng.randrange(2)))
    if seed % 5 == 0:
        m["scenarios"][0]["weight"]="0"
        m["scenarios"][1]["weight"]="1"
    m["constraints"] = [dict(id=f"r{j}", coefficients={v["id"]:q(-5,5) for v in m["variables"]},
                             min=str(rng.randint(-5,0)) if j else None,
                             max=str(rng.randint(0,7)) if j != 1 else None) for j in range(3)]
    m["budget"]=q(0,10)
    return m


def reference(spec, box=None):
    vs = sorted(spec["variables"], key=lambda v:v["id"])
    ss = sorted(spec["scenarios"], key=lambda s:s["id"])
    bounds = box or [(v["lower"],v["upper"]) for v in vs]
    for x in itertools.product(*(range(lo,hi+1) for lo,hi in bounds)):
        cost = sum(F(v["cost"])*n for v,n in zip(vs,x))
        if cost > F(spec["budget"]): continue
        for c in spec["constraints"]:
            value = sum(F(c["coefficients"].get(v["id"],"0"))*n for v,n in zip(vs,x))
            if (c["min"] is not None and value < F(c["min"])) or (c["max"] is not None and value > F(c["max"])): break
        else:
            margins = tuple(F(s["baseline"])+sum(F(v["effects"][s["id"]])*n for v,n in zip(vs,x)) for s in ss)
            expected = sum(F(s["weight"])*g for s,g in zip(ss,margins))
            yield x,margins,(min(margins),expected,-cost,tuple(-n for n in x)),all(g>=F(s["floor"]) and (not s["require_positive"] or g>0) for s,g in zip(ss,margins))


def run_model(m):
    plan=seal_integer(m)
    trust=sha256(plan)
    raw=solve_integer(plan,trusted_sha256=trust)
    result=verify_integer(raw,plan,trusted_sha256=trust)
    return plan,raw,result


class IntegerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan,cls.raw,cls.result=run_model(fixture())

    def test_trillion_assignments(self):
        self.assertEqual(self.result["summary"]["assignments"],2*11**12)
        self.assertLess(self.result["summary"]["tree_nodes"],2000)
        self.assertEqual(self.result["winner"]["maximin"],"119")
        self.assertEqual(self.result["winner"]["cost"],"12")
        self.assertEqual(self.result["winner"]["values"]["q00"],10)
        self.assertEqual(self.result["winner"]["values"]["a-enable"],1)

    def test_exact_reference_and_bounds(self):
        optimal=infeasible=0
        for seed in range(64):
            with self.subTest(seed=seed):
                m=random_model(seed)
                plan,raw,result=run_model(m)
                candidates=[(score,x) for x,_,score,ok in reference(m) if ok]
                if candidates:
                    optimal+=1
                    winner=max(candidates)[1]
                    self.assertEqual(tuple(result["winner"]["values"][k] for k in sorted(result["winner"]["values"])),winner)
                else:
                    infeasible+=1
                    self.assertEqual(result["status"],"infeasible")
                model=ExactIntegerModel(approved(plan,sha256(plan)))
                rng=random.Random(seed+100)
                for _ in range(4):
                    box=tuple(sorted((rng.randint(lo,hi),rng.randint(lo,hi))) for lo,hi in model.initial)
                    candidates=list(reference(m,box))
                    failure,states=model.resource_states(box)
                    if failure:
                        self.assertFalse(candidates)
                    else:
                        upper,bound,_=model.bounds(box,states)
                        for _,margins,score,_ in candidates:
                            self.assertTrue(all(x<=y for x,y in zip(margins,upper)))
                            self.assertLessEqual(score,bound)
        self.assertGreater(optimal,0)
        self.assertGreater(infeasible,0)

    def test_canonical_permutation(self):
        m=fixture()
        for k in ("variables","scenarios","constraints"):
            m[k].reverse()
        self.assertEqual(seal_integer(m),self.plan)
        self.assertEqual(solve_integer(self.plan,trusted_sha256=sha256(self.plan)),self.raw)

    def test_tampering(self):
        def rejects(fn):
            c=json.loads(self.raw)
            fn(c)
            with self.assertRaises(OptimizationDenied):
                verify_integer(canonical(c),self.plan,trusted_sha256=sha256(self.plan))
        rejects(lambda c:c["proof"].pop())
        rejects(lambda c:c["proof"].append({"kind":"leaf"}))
        rejects(lambda c:c["proof"][0].update(cut=100))
        rejects(lambda c:c["proof"][0].update(first="lower" if c["proof"][0]["first"]=="upper" else "upper"))
        rejects(lambda c:next(n for n in c["proof"] if n["kind"]=="objective")["bound"].update(expected_upper="0"))
        rejects(lambda c:c["winner"]["values"].update(q00=9))
        rejects(lambda c:c["summary"].update(assignments=0))
        rejects(lambda c:c.update(winner=None,status="infeasible"))

    def test_alternate_valid_partition(self):
        m=fixture(); m["variables"]=m["variables"][:1]; m["constraints"]=[]
        for s in m["scenarios"]: s.update(baseline="1")
        plan,_,result=run_model(m)
        model=ExactIntegerModel(approved(plan,sha256(plan)))
        proof=[dict(kind="split",variable="a-enable",cut=0,first="upper"),dict(kind="leaf"),dict(kind="leaf")]
        from kvz_integer_verify import summary,counters,CERTIFICATE
        counts=counters();counts["leaf"]=2
        raw=canonical(dict(schema=CERTIFICATE,model_sha256=sha256(plan),status="optimal",winner=result["winner"],proof=proof,summary=summary(model,counts,counts,3)))
        self.assertTrue(verify_integer(raw,plan,trusted_sha256=sha256(plan))["verified"])

    def test_strict_floor_and_fixed_domain(self):
        m=fixture();m["variables"]=m["variables"][:1];m["constraints"]=[]
        m["variables"][0].update(lower=0,upper=0)
        for s in m["scenarios"]: s.update(baseline="0",floor="0",require_positive=False)
        self.assertEqual(run_model(m)[2]["status"],"optimal")
        m["scenarios"][1].update(require_positive=True,weight="0")
        m["scenarios"][0]["weight"]="1"
        self.assertEqual(run_model(m)[2]["status"],"infeasible")

    def test_invalid_models(self):
        for fn in (lambda m:m["variables"][0].update(upper=2),lambda m:m["variables"][0].update(lower=False),lambda m:m["variables"][0].update(cost="-1"),lambda m:m["constraints"][0]["coefficients"].update(unknown="1"),lambda m:m["constraints"][0].update(min="1"),lambda m:m["scenarios"][0].update(weight="0.9"),lambda m:m["variables"][1].update(upper=1000001)):
            m=fixture();fn(m)
            with self.assertRaises(OptimizationDenied):seal_integer(m)

    def test_limits_and_trust(self):
        for key,value in (("max_nodes",1),("max_proof_bytes",20)):
            m=fixture();m["limits"][key]=value
            plan=seal_integer(m)
            with self.assertRaises(OptimizationDenied):solve_integer(plan,trusted_sha256=sha256(plan))
        with self.assertRaises(OptimizationDenied):solve_integer(self.plan,trusted_sha256="0"*64)
        with self.assertRaises(OptimizationDenied):verify_integer(self.raw,self.plan,trusted_sha256="0"*64)
        event=Event();event.set()
        for fn,args in ((solve_integer,(self.plan,)),(verify_integer,(self.raw,self.plan))):
            with self.assertRaisesRegex(OptimizationDenied,"cancelled"):
                fn(*args,trusted_sha256=sha256(self.plan),cancel_event=event)

    def test_independent_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);(p/"plan").write_bytes(self.plan);(p/"proof").write_bytes(self.raw)
            proc=subprocess.run([sys.executable,"-B","-m","kvz_integer_verify",str(p/"plan"),str(p/"proof"),"--trust-sha256",sha256(self.plan)],capture_output=True,text=True,check=True)
            self.assertTrue(json.loads(proc.stdout)["verified"])
            code="import sys,kvz_integer_verify; assert 'kvz_integer' not in sys.modules and 'kivrenza' not in sys.modules"
            subprocess.run([sys.executable,"-B","-c",code],check=True)
            proc=subprocess.run([sys.executable,"-B","-m","kvz_integer","solve",str(p/"plan"),"--trust-sha256",sha256(self.plan),"--out",str(p/"proof")],capture_output=True,text=True)
            self.assertNotEqual(proc.returncode,0)
            self.assertEqual((p/"proof").read_bytes(),self.raw)


if __name__=="__main__":unittest.main()
