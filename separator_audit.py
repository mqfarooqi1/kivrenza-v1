"""Reproduce separator discovery, context reuse and previous-engine comparison."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from kvz_capabilities import sha256,canonical
from kvz_integer_verify import seal_integer
from kvz_separator import solve_separator
from kvz_separator_verify import verify_separator,OptimizationDenied
from kvz_decompose import solve_decomposition
from kvz_decompose_verify import verify_decomposition


def run(model,compare=False):
    plan=seal_integer(model);trust=sha256(plan)
    start=time.perf_counter()
    raw=solve_separator(plan,trusted_sha256=trust)
    solve=time.perf_counter()-start
    start=time.perf_counter()
    result=verify_separator(raw,plan,trusted_sha256=trust)
    verify=time.perf_counter()-start
    with tempfile.TemporaryDirectory() as tmp:
        a=Path(tmp)/"plan";b=Path(tmp)/"proof"
        a.write_bytes(plan);b.write_bytes(raw)
        checked=subprocess.run([sys.executable,"-B","-m","kvz_separator_verify",str(a),str(b),"--trust-sha256",trust],
                               capture_output=True,text=True,check=True)
        assert json.loads(checked.stdout)==result
    c=json.loads(raw)
    case=next(c for c in c["cases"] if c["kind"]=="compose")
    case["contexts"][0]=1-case["contexts"][0]
    try:verify_separator(canonical(c),plan,trusted_sha256=trust)
    except OptimizationDenied:pass
    else:raise AssertionError("forged context reference accepted")
    report=dict(model_sha256=trust,certificate_bytes=len(raw),solve_seconds=round(solve,6),verify_seconds=round(verify,6),
                independent_process_verified=True,forged_context_reference_rejected=True,**result)
    if compare:
        start=time.perf_counter()
        prev=solve_decomposition(plan,trusted_sha256=trust)
        elapsed=time.perf_counter()-start
        checked=verify_decomposition(prev,plan,trusted_sha256=trust)
        assert checked["winner"]==result["winner"]
        report["previous"]=dict(certificate_bytes=len(prev),work_records=checked["summary"]["work_records"],
                                components=checked["summary"]["components"],solve_seconds=round(elapsed,6))
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    model=json.loads(Path(__file__).with_name("separator.example.json").read_text(encoding="utf8"))
    connected=run(model)
    # Identical smaller connected model on both engines; three pairs per hub.
    small=json.loads(json.dumps(model))
    ids={"r00","r01","r02","r06","r07","r08","exclusive"}
    small["constraints"]=[c for c in small["constraints"] if c["id"] in ids]
    names={k for c in small["constraints"] for k in c["coefficients"]}
    small["variables"]=[v for v in small["variables"] if v["id"] in names]
    small["budget"]="6"
    measured=run(small,True)
    report=dict(synthetic=True,python=sys.version.split()[0],connected=connected,small_comparison=measured)
    args.output.write_bytes((json.dumps(report,indent=2)+"\n").encode())
    for key,r in report.items():
        if isinstance(r,dict):print(key,json.dumps({k:r[k] for k in ("certificate_bytes","solve_seconds","verify_seconds","winner","summary")}),r.get("previous"))


if __name__=="__main__":main()
