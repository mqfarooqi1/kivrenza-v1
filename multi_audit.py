"""Reproduce multi-row integer reasoning, previous-engine comparison and tamper checks."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from kvz_capabilities import sha256,canonical
from kvz_integer_verify import seal_integer
from kvz_constraint import solve_constraints
from kvz_constraint_verify import verify_constraints
from kvz_multi import solve_multi
from kvz_multi_verify import verify_multi,OptimizationDenied


def run(model, compare=False):
    plan=seal_integer(model);trust=sha256(plan)
    start=time.perf_counter()
    raw=solve_multi(plan,trusted_sha256=trust)
    solve=time.perf_counter()-start
    start=time.perf_counter()
    result=verify_multi(raw,plan,trusted_sha256=trust)
    verify=time.perf_counter()-start
    with tempfile.TemporaryDirectory() as tmp:
        a=Path(tmp)/"plan";b=Path(tmp)/"proof"
        a.write_bytes(plan);b.write_bytes(raw)
        checked=subprocess.run([sys.executable,"-B","-m","kvz_multi_verify",str(a),str(b),"--trust-sha256",trust],
                               capture_output=True,text=True,check=True)
        assert json.loads(checked.stdout)==result
    c=json.loads(raw)
    c["cuts"][0]["upper"]=str(int(c["cuts"][0]["upper"])-1)
    try:verify_multi(canonical(c),plan,trusted_sha256=trust)
    except OptimizationDenied:pass
    else:raise AssertionError("forged derived bound accepted")
    report=dict(model_sha256=trust,certificate_bytes=len(raw),solve_seconds=round(solve,6),verify_seconds=round(verify,6),
                independent_process_verified=True,forged_cut_rejected=True,**result)
    if compare:
        start=time.perf_counter()
        old=solve_constraints(plan,trusted_sha256=trust)
        old_time=time.perf_counter()-start
        old_checked=verify_constraints(old,plan,trusted_sha256=trust)
        assert old_checked["status"]==result["status"] and old_checked["winner"]==result["winner"]
        report["previous"]=dict(certificate_bytes=len(old),proof_nodes=old_checked["summary"]["proof_nodes"],solve_seconds=round(old_time,6))
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    model=json.loads(Path(__file__).with_name("multi.example.json").read_text(encoding="utf8"))
    large=run(model)
    for v in model["variables"]:
        if v["id"].startswith("a-free"):v["upper"]=1
    small=run(model,True)
    model["scenarios"][0]["floor"]="0"
    model["variables"]=[v for v in model["variables"] if not v["id"].startswith("a-free")]
    optimal=run(model,True)
    report=dict(synthetic=True,python=sys.version.split()[0],large_conflict=large,small_comparison=small,optimal_comparison=optimal)
    args.output.write_bytes((json.dumps(report,indent=2)+"\n").encode())
    for k,r in report.items():
        if isinstance(r,dict):print(k,json.dumps({n:r[n] for n in ("certificate_bytes","solve_seconds","verify_seconds","summary")}),r.get("previous"))


if __name__=="__main__":main()
