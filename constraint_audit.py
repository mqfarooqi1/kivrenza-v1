"""Reproduce exact propagation and irreducible conflict diagnosis."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from kvz_capabilities import sha256, canonical
from kvz_integer import solve_integer
from kvz_integer_verify import seal_integer, verify_integer
from kvz_constraint import solve_constraints
from kvz_constraint_verify import verify_constraints, OptimizationDenied


def run(name):
    model=json.loads(Path(__file__).with_name(name).read_text(encoding="utf8"))
    plan=seal_integer(model); trust=sha256(plan)
    start=time.perf_counter()
    raw=solve_constraints(plan,trusted_sha256=trust)
    solve=time.perf_counter()-start
    start=time.perf_counter()
    result=verify_constraints(raw,plan,trusted_sha256=trust)
    verify=time.perf_counter()-start
    with tempfile.TemporaryDirectory() as tmp:
        a=Path(tmp)/"plan"; b=Path(tmp)/"proof"
        a.write_bytes(plan);b.write_bytes(raw)
        check=subprocess.run([sys.executable,"-B","-m","kvz_constraint_verify",str(a),str(b),"--trust-sha256",trust],capture_output=True,text=True,check=True)
        assert json.loads(check.stdout)==result
    c=json.loads(raw)
    next(n for n in c["proof"] if n["kind"]=="tighten")["upper"]=-1
    try:verify_constraints(canonical(c),plan,trusted_sha256=trust)
    except OptimizationDenied:pass
    else:raise AssertionError("forged tightening accepted")
    report=dict(model_sha256=trust,certificate_bytes=len(raw),solve_seconds=round(solve,6),verify_seconds=round(verify,6),
                independent_process_verified=True,forged_tightening_rejected=True,**result)
    if result["status"]=="optimal":
        previous=solve_integer(plan,trusted_sha256=trust)
        checked=verify_integer(previous,plan,trusted_sha256=trust)
        assert checked["winner"]==result["winner"]
        report["previous_proof_nodes"]=checked["summary"]["tree_nodes"]
        report["previous_certificate_bytes"]=len(previous)
    else:
        c=json.loads(raw)
        row=c["core"]["rows"][0]
        c["core"]["removal_witnesses"][row]={k:0 for k in c["core"]["removal_witnesses"][row]}
        try:verify_constraints(canonical(c),plan,trusted_sha256=trust)
        except OptimizationDenied:report["forged_removal_witness_rejected"]=True
        else:raise AssertionError("forged witness accepted")
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    report=dict(synthetic=True,python=sys.version.split()[0],
                conflict=run("constraint.example.json"),allocation=run("integer.example.json"))
    args.output.write_bytes((json.dumps(report,indent=2)+"\n").encode())
    print(json.dumps(report,indent=2))


if __name__=="__main__":main()
