"""Reproduce hierarchical frontier proofs and an identical-model comparison."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from kvz_capabilities import sha256,canonical
from kvz_integer_verify import seal_integer
from kvz_junction import solve_junction
from kvz_junction_verify import verify_junction,OptimizationDenied
from kvz_separator import solve_separator
from kvz_separator_verify import verify_separator


def run(model,compare=False):
    plan=seal_integer(model);trust=sha256(plan)
    start=time.perf_counter()
    raw=solve_junction(plan,trusted_sha256=trust)
    solve=time.perf_counter()-start
    start=time.perf_counter()
    result=verify_junction(raw,plan,trusted_sha256=trust)
    verify=time.perf_counter()-start
    with tempfile.TemporaryDirectory() as tmp:
        a=Path(tmp)/"plan";b=Path(tmp)/"proof"
        a.write_bytes(plan);b.write_bytes(raw)
        checked=subprocess.run([sys.executable,"-B","-m","kvz_junction_verify",str(a),str(b),"--trust-sha256",trust],
                               capture_output=True,text=True,check=True)
        assert json.loads(checked.stdout)==result
    c=json.loads(raw)
    next(b for b in c["bags"] if b["children"])["children"].pop()
    try:verify_junction(canonical(c),plan,trusted_sha256=trust)
    except OptimizationDenied:pass
    else:raise AssertionError("forged child dependency accepted")
    report=dict(model_sha256=trust,certificate_bytes=len(raw),solve_seconds=round(solve,6),verify_seconds=round(verify,6),
                independent_process_verified=True,forged_child_dependency_rejected=True,**result)
    if compare:
        start=time.perf_counter()
        prev=solve_separator(plan,trusted_sha256=trust)
        elapsed=time.perf_counter()-start
        checked=verify_separator(prev,plan,trusted_sha256=trust)
        assert checked["winner"]==result["winner"]
        report["previous"]=dict(certificate_bytes=len(prev),work_records=checked["summary"]["work_records"],
                                separator=checked["summary"]["separator"],solve_seconds=round(elapsed,6))
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    model=json.loads(Path(__file__).with_name("junction.example.json").read_text(encoding="utf8"))
    connected=run(model)
    extended=json.loads(json.dumps(model))
    for i in range(7):
        extended["variables"].append(dict(id=f"c{i:02d}",kind="integer",lower=0,upper=1000000,cost="0",
                                   effects={"normal":"1/1000000","stress":"1/1000000"}))
    large=run(extended)
    small=json.loads(json.dumps(model))
    small["constraints"]=small["constraints"][:9]
    names={k for c in small["constraints"] for k in c["coefficients"]}
    small["variables"]=[v for v in small["variables"] if v["id"] in names]
    measured=run(small,True)
    report=dict(synthetic=True,python=sys.version.split()[0],connected=connected,extended=large,comparison=measured)
    args.output.write_bytes((json.dumps(report,indent=2)+"\n").encode())
    for k,r in report.items():
        if isinstance(r,dict):print(k,json.dumps({k:r[k] for k in ("certificate_bytes","solve_seconds","verify_seconds","winner","summary")}),r.get("previous"))


if __name__=="__main__":main()
