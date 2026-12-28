import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from threading import Event

from kvz_capabilities import canonical,sha256
from kvz_integer_verify import seal_integer,approved,ExactIntegerModel,OptimizationDenied,Deadline
from kvz_junction import solve_junction,elimination_order
from kvz_junction_verify import verify_junction,forest
from test_integer import random_model,reference
from test_decomposition import allocation


def chain(groups=12,extra=0,budget=10):
    m=allocation(groups=1,budget=budget)
    m["variables"]=[];m["constraints"]=[]
    for prefix,n in (("a",groups),("b",groups+1)):
        for i in range(n):
            m["variables"].append(dict(id=f"{prefix}{i:02d}",kind="binary",lower=0,upper=1,cost="1",
                                       effects={"normal":"2" if (i+(prefix=="b"))%2==0 else "0",
                                                "stress":"0" if (i+(prefix=="b"))%2==0 else "2"}))
    for i in range(groups):
        m["constraints"].append(dict(id=f"tri{i:02d}",coefficients={f"a{i:02d}":"1",f"b{i:02d}":"1",f"b{i+1:02d}":"1"},min=None,max="1"))
    for i in range(extra):
        m["variables"].append(dict(id=f"c{i:02d}",kind="integer",lower=0,upper=1000000,cost="0",
                                   effects={"normal":"1/1000000","stress":"1/1000000"}))
    return m


def run(m):
    a=seal_integer(m);t=sha256(a)
    raw=solve_junction(a,trusted_sha256=t)
    return a,raw,verify_junction(raw,a,trusted_sha256=t)


class JunctionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan,cls.raw,cls.result=run(chain())

    def test_long_connected_hierarchy(self):
        r=self.result;s=r["summary"]
        self.assertEqual(s["assignments"],2**25)
        self.assertEqual(s["bags"],25)
        self.assertEqual(s["root_messages"],1)
        self.assertEqual(s["induced_width"],2)
        self.assertGreater(s["tree_depth"],6)
        self.assertLess(s["work_records"],5000)
        self.assertEqual(r["winner"]["maximin"],"10")
        self.assertEqual(r["winner"]["cost"],"10")

    def test_large_leaf_ranges_and_multiple_roots(self):
        _,_,r=run(chain(extra=7))
        s=r["summary"]
        self.assertEqual(s["assignments"],2**25*1000001**7)
        self.assertEqual(s["root_messages"],8)
        self.assertEqual(r["winner"]["maximin"],"17")
        self.assertTrue(all(r["winner"]["values"][f"c{i:02d}"]==1000000 for i in range(7)))

    def test_fill_edges_and_row_ownership(self):
        m=allocation(groups=2,budget=4)
        m["constraints"]=[dict(id=f"edge{i}",coefficients={a:"1",b:"1"},min=None,max="1")
                          for i,(a,b) in enumerate((("a00","a01"),("a01","b00"),("b00","b01"),("b01","a00")))]
        a,_,r=run(m)
        model=ExactIntegerModel(approved(a,sha256(a)))
        order=elimination_order(model,Deadline(time.monotonic(),10000,None))
        bags,roots=forest(model,order)
        self.assertEqual(len(roots),1)
        self.assertTrue(any(len(b.separator)==2 for b in bags.values()))
        self.assertEqual(sorted(k for b in bags.values() for k,_,_ in b.rows),sorted(k for k,_,_ in model.rows[1:]))
        expected=[(score,x) for x,_,score,ok in reference(m) if ok]
        self.assertEqual(tuple(r["winner"]["values"].values()),max(expected)[1])

    def test_signed_rational_strict_and_constant(self):
        m=chain(groups=3,budget=3)
        m["constraints"][0].update(coefficients={"a00":"1/2","b00":"-3/2","b01":"1"},min="-1/2",max="1")
        m["scenarios"][0].update(floor="0",require_positive=True)
        _,_,r=run(m)
        expected=[(score,x) for x,_,score,ok in reference(m) if ok]
        self.assertEqual(tuple(r["winner"]["values"].values()),max(expected)[1])
        m["constraints"].append(dict(id="impossible",coefficients={},min="1",max=None))
        self.assertEqual(run(m)[2]["status"],"infeasible")
        m=chain(groups=3,budget=0)
        m["scenarios"][0].update(floor="0",require_positive=True)
        self.assertEqual(run(m)[2]["status"],"infeasible")

    def test_exhaustive_random_and_chain(self):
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
        for n in (1,2,3,4):
            m=chain(groups=n,budget=n);_,_,r=run(m)
            expected=[(score,x) for x,_,score,ok in reference(m) if ok]
            self.assertEqual(tuple(r["winner"]["values"].values()),max(expected)[1])

    def test_tampering(self):
        def rejects(fn):
            c=json.loads(self.raw);fn(c)
            with self.assertRaises(OptimizationDenied):
                verify_junction(canonical(c),self.plan,trusted_sha256=sha256(self.plan))
        rejects(lambda c:c["order"].reverse())
        rejects(lambda c:c["bags"].pop())
        rejects(lambda c:c["bags"][0]["separator"].pop())
        rejects(lambda c:c["bags"][0]["contexts"].pop())
        rejects(lambda c:c["bags"][0]["contexts"][0]["context"].__setitem__(0,False))
        rejects(lambda c:c["bags"][0]["contexts"][0]["leaf"]["proof"].pop())
        def internal(c):return next(b for b in c["bags"] if b["children"])
        rejects(lambda c:internal(c)["children"].pop())
        rejects(lambda c:internal(c)["contexts"][0]["branches"].pop())
        rejects(lambda c:internal(c)["contexts"][0]["union"]["coverage"].pop())
        def composed(c):
            return next(r for b in c["bags"] for ctx in b["contexts"] if "branches" in ctx for r in ctx["branches"] if r["kind"]=="compose")
        rejects(lambda c:composed(c)["stages"].pop())
        rejects(lambda c:c["root_stages"].pop())
        rejects(lambda c:c["summary"].update(induced_width=0))
        rejects(lambda c:c["winner"]["values"].update(a00=1-c["winner"]["values"]["a00"]))

    def test_bounded_order_and_frontier_limits(self):
        m=allocation(groups=4)
        m["constraints"]=[dict(id="dense",coefficients={v["id"]:"1" for v in m["variables"]},min=None,max="4")]
        a=seal_integer(m)
        with self.assertRaisesRegex(OptimizationDenied,"junction_no_bounded_order"):
            solve_junction(a,trusted_sha256=sha256(a))
        m=allocation(groups=1)
        for v in m["variables"]:
            v["kind"]="integer";v["upper"]=100
        a=seal_integer(m)
        with self.assertRaisesRegex(OptimizationDenied,"junction_no_bounded_order"):
            solve_junction(a,trusted_sha256=sha256(a))

    def test_resource_limits_cancellation_determinism(self):
        self.assertEqual(solve_junction(self.plan,trusted_sha256=sha256(self.plan)),self.raw)
        for key,value in (("max_nodes",1),("max_proof_bytes",20)):
            m=chain(groups=3);m["limits"][key]=value;a=seal_integer(m)
            with self.assertRaises(OptimizationDenied):solve_junction(a,trusted_sha256=sha256(a))
        e=Event();e.set()
        for fn,args in ((solve_junction,(self.plan,)),(verify_junction,(self.raw,self.plan))):
            with self.assertRaisesRegex(OptimizationDenied,"cancelled"):fn(*args,trusted_sha256=sha256(self.plan),cancel_event=e)
        with self.assertRaises(OptimizationDenied):verify_junction(self.raw,self.plan,trusted_sha256="0"*64)

    def test_independent_cli(self):
        with tempfile.TemporaryDirectory() as folder:
            a=Path(folder)/"plan";b=Path(folder)/"proof";a.write_bytes(self.plan);b.write_bytes(self.raw)
            p=subprocess.run([sys.executable,"-B","-m","kvz_junction_verify",str(a),str(b),"--trust-sha256",sha256(self.plan)],capture_output=True,text=True,check=True)
            self.assertEqual(json.loads(p.stdout),self.result)
            subprocess.run([sys.executable,"-B","-c","import sys,kvz_junction_verify; assert not {'kvz_junction','kvz_separator','kvz_decompose','kvz_multi','kivrenza'} & sys.modules.keys()"],check=True)
            p=subprocess.run([sys.executable,"-B","-m","kvz_junction","solve",str(a),"--trust-sha256",sha256(self.plan),"--out",str(b)],capture_output=True,text=True)
            self.assertNotEqual(p.returncode,0);self.assertEqual(b.read_bytes(),self.raw)


if __name__=="__main__":unittest.main()
