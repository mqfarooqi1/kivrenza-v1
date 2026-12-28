import copy
from fractions import Fraction
import json
from pathlib import Path
import random
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch

from kvz_capabilities import canonical,sha256
from kvz_optimize import solve_optimization
from kvz_optimize_verify import (OptimizationDenied,ExactModel,seal_optimization,verify_optimization,
                                  approved_model,proof_summary)
from optimization_example import fixture


def solve(spec):
    approval=seal_optimization(spec)
    h=sha256(approval)
    proof=solve_optimization(approval,trusted_sha256=h)
    checked=verify_optimization(proof,approval,trusted_sha256=h)
    assert checked["verified"]
    return approval,proof,json.loads(proof)


def exhaustive(spec):
    # Independent direct exhaustive oracle for small models: no shared
    # solver bound or model score functions.
    items=sorted(spec["items"],key=lambda i:i["id"])
    scenarios=spec["scenarios"];best=None;best_mask=None
    for mask in range(1<<len(items)):
        active=[i for j,i in enumerate(items) if mask&(1<<j)]
        cost=sum((Fraction(i["cost"]) for i in active),Fraction(0))
        if cost>Fraction(spec["budget"]):continue
        margins=[Fraction(s["baseline"])+sum((Fraction(i["effects"][s["id"]]) for i in active),Fraction(0)) for s in scenarios]
        if any(v<Fraction(s["floor"]) or s["require_positive"] and v<=0 for v,s in zip(margins,scenarios)):continue
        score=(min(margins),sum((v*Fraction(s["weight"]) for v,s in zip(margins,scenarios)),Fraction(0)),-cost,-mask)
        if best is None or score>best:best,best_mask=score,mask
    return best_mask


class OptimizationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec=fixture()
        cls.approval,cls.proof,cls.result=solve(cls.spec)

    def test_large_search_proof(self):
        obj=self.result
        self.assertEqual(obj["winner"]["mask"],255)
        self.assertEqual(obj["winner"]["maximin"],"227")
        self.assertEqual(obj["summary"]["assignments"],1<<32)
        self.assertLess(obj["summary"]["tree_nodes"],200)
        self.assertEqual(sum(obj["summary"]["covered_assignments"].values()),1<<32)
        self.assertGreater(obj["summary"]["pruned_assignments"],(1<<32)-100)

    def test_maximum_48_choices_and_zero_weight_constraint(self):
        spec=fixture(48)
        spec["scenarios"][0]["weight"]="1"
        spec["scenarios"][1]["weight"]="0"
        # Stress remains an all-world constraint despite zero weight.
        spec["scenarios"][1]["floor"]="355"
        _,_,obj=solve(spec)
        self.assertEqual(obj["summary"]["assignments"],1<<48)
        self.assertEqual(obj["winner"]["mask"],255)
        self.assertEqual(obj["winner"]["margins"]["stress"],"355")
        self.assertLess(obj["summary"]["tree_nodes"],200)
        spec["scenarios"][1]["floor"]="356"
        _,_,obj=solve(spec)
        self.assertEqual(obj["status"],"infeasible")

    def test_random_exact_exhaustive_parity(self):
        rng=random.Random(683)
        for k in range(24):
            spec=fixture(6)
            spec["budget"]=str(rng.randrange(0,6))
            for s in spec["scenarios"]:
                s["baseline"]=str(rng.randrange(-4,5))
                s["floor"]=str(rng.randrange(-3,3))
                s["require_positive"]=bool(rng.randrange(2))
            for item in spec["items"]:
                item["cost"]=str(Fraction(rng.randrange(0,6),2))
                item["effects"]={s["id"]:str(Fraction(rng.randrange(-7,8),2)) for s in spec["scenarios"]}
            _,_,obj=solve(spec)
            picked=obj["winner"]["mask"] if obj["winner"] else None
            self.assertEqual(picked,exhaustive(spec),k)

    def test_bound_admissible_for_every_small_prefix(self):
        spec=fixture(5);spec["budget"]="5/2"
        spec["items"][0]["cost"]="0";spec["items"][1]["effects"]["stress"]="-3"
        spec["items"][2]["cost"]="3/2";spec["items"][3]["effects"]["normal"]="-5"
        model=ExactModel(approved_model(seal_optimization(spec),sha256(seal_optimization(spec))))
        for length in range(model.n+1):
            for prefix in range(1<<length):
                path=format(prefix,f"0{length}b") if length else ""
                state=model.prefix(path)
                if state.cost>model.budget:continue
                upper,score,_=model.bounds(state)
                for tail in range(1<<(model.n-length)):
                    suffix=format(tail,f"0{model.n-length}b") if length<model.n else ""
                    leaf=model.prefix(path+suffix)
                    if leaf.cost>model.budget:continue
                    self.assertTrue(all(a>=b for a,b in zip(upper,leaf.margins)))
                    self.assertGreaterEqual(score,model.score(leaf))

    def test_zero_cost_and_tie_mask(self):
        spec=fixture(3);spec["budget"]="0"
        for i in spec["items"]:
            i["cost"]="0";i["effects"]={"normal":"0","stress":"0"}
        spec["scenarios"][1]["baseline"]="0"
        _,_,obj=solve(spec)
        self.assertEqual(obj["winner"]["mask"],0)
        self.assertEqual(obj["winner"]["cost"],"0")

    def test_strict_floor_and_infeasibility(self):
        spec=fixture(4);spec["budget"]="0"
        spec["scenarios"][0]["require_positive"]=True
        _,_,obj=solve(spec)
        self.assertEqual(obj["status"],"infeasible")
        self.assertIsNone(obj["winner"])
        self.assertEqual(obj["proof"],[dict(prefix="",reason="floor",scenario="normal",upper="0")])

    def test_forged_proof_nodes_and_winner(self):
        failures=[]
        for mode in ("omit","overlap","bound","winner","summary","order","leaf"):
            obj=copy.deepcopy(self.result)
            if mode=="omit":obj["proof"].pop()
            elif mode=="overlap":obj["proof"].insert(1,obj["proof"][0])
            elif mode=="bound":
                node=next(x for x in obj["proof"] if x["reason"]=="objective")
                node["bound"]["maximin_upper"]="999999"
            elif mode=="winner":
                m=ExactModel(approved_model(self.approval,sha256(self.approval)))
                obj["winner"]=m.witness(m.from_mask(127))
            elif mode=="summary":obj["summary"]["pruned_assignments"]+=1
            elif mode=="order":obj["proof"].reverse()
            else:obj["proof"][0]=dict(prefix=obj["proof"][0]["prefix"],reason="leaf")
            with self.subTest(mode=mode),self.assertRaises(OptimizationDenied):
                verify_optimization(canonical(obj),self.approval,trusted_sha256=sha256(self.approval))
        with self.assertRaisesRegex(OptimizationDenied,"invalid_optimization_proof"):
            verify_optimization(self.proof+b"\n",self.approval,trusted_sha256=sha256(self.approval))

    def test_alternative_full_partition_valid_without_search(self):
        spec=fixture(4);spec["budget"]="2"
        approval,_,obj=solve(spec)
        proof=[dict(prefix=format(i,"04b"),reason="leaf") for i in range(16)]
        obj["proof"]=proof;obj["summary"]=proof_summary(proof,4)
        with patch("kvz_optimize.solve_optimization",side_effect=AssertionError("solver called")):
            self.assertTrue(verify_optimization(canonical(obj),approval,trusted_sha256=sha256(approval))["verified"])

    def test_node_budget_cancellation_and_proof_limit(self):
        for key in ("max_nodes","max_proof_bytes"):
            spec=fixture(4);spec["limits"][key]=1
            a=seal_optimization(spec)
            with self.assertRaises(OptimizationDenied):solve_optimization(a,trusted_sha256=sha256(a))
        event=threading.Event();event.set()
        with self.assertRaisesRegex(OptimizationDenied,"cancelled"):
            solve_optimization(self.approval,trusted_sha256=sha256(self.approval),cancel_event=event)
        with self.assertRaisesRegex(OptimizationDenied,"optimization_approval_mismatch"):
            solve_optimization(self.approval,trusted_sha256="0"*64)

    def test_validation_and_canonical_order(self):
        spec=copy.deepcopy(self.spec);spec["items"].reverse();spec["scenarios"].reverse()
        self.assertEqual(seal_optimization(spec),self.approval)
        for mode in ("float","duplicate","missing","weight","negative","strict","limit"):
            spec=fixture(4)
            if mode=="float":spec["items"][0]["cost"]=1.0
            elif mode=="duplicate":spec["items"].append(spec["items"][0])
            elif mode=="missing":del spec["items"][0]["effects"]["stress"]
            elif mode=="weight":spec["scenarios"][0]["weight"]="1"
            elif mode=="negative":spec["items"][0]["cost"]="-1"
            elif mode=="strict":spec["scenarios"][0]["require_positive"]=1
            else:spec["limits"]["max_nodes"]=200001
            with self.subTest(mode=mode),self.assertRaises(OptimizationDenied):seal_optimization(spec)

    def test_cli_and_independent_process(self):
        with TemporaryDirectory() as d:
            p=Path(d);model=p/"model";model.write_bytes(canonical(self.spec))
            approval=p/"approval";proof=p/"proof"
            cli=[sys.executable,"-B","kvz_optimize.py"]
            result=subprocess.run(cli+["seal",str(model),"--out",str(approval)],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual(approval.read_bytes(),self.approval)
            result=subprocess.run(cli+["solve",str(approval),"--trust-sha256",sha256(self.approval),"--out",str(proof)],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual(proof.read_bytes(),self.proof)
            code="""import sys,json
from pathlib import Path
from kvz_optimize_verify import verify_optimization
out=verify_optimization(Path(sys.argv[1]).read_bytes(),Path(sys.argv[2]).read_bytes(),trusted_sha256=sys.argv[3])
assert 'kvz_optimize' not in sys.modules and 'kivrenza' not in sys.modules
print(json.dumps(out))
"""
            result=subprocess.run([sys.executable,"-B","-c",code,str(proof),str(approval),sha256(self.approval)],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertTrue(json.loads(result.stdout)["verified"])
            result=subprocess.run([sys.executable,"-B","kvz_optimize_verify.py",str(approval),str(proof),
                                      "--trust-sha256",sha256(self.approval)],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertTrue(json.loads(result.stdout)["verified"])


if __name__=="__main__":unittest.main()
