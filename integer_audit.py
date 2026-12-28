"""Reproduce the synthetic exact integer proof and tampering checks."""
import argparse
import json
from pathlib import Path
import sys
import subprocess
import tempfile
import time
from kvz_capabilities import canonical, sha256
from kvz_integer import solve_integer
from kvz_integer_verify import seal_integer, verify_integer, OptimizationDenied


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    model=json.loads(Path(__file__).with_name("integer.example.json").read_text(encoding="utf8"))
    plan=seal_integer(model); trust=sha256(plan)
    start=time.perf_counter()
    raw=solve_integer(plan,trusted_sha256=trust)
    solve=time.perf_counter()-start
    start=time.perf_counter()
    result=verify_integer(raw,plan,trusted_sha256=trust)
    verify=time.perf_counter()-start
    with tempfile.TemporaryDirectory() as tmp:
        a=Path(tmp)/"plan"; b=Path(tmp)/"proof"
        a.write_bytes(plan); b.write_bytes(raw)
        proc=subprocess.run([sys.executable,"-B","-m","kvz_integer_verify",str(a),str(b),"--trust-sha256",trust],capture_output=True,text=True,check=True)
        assert json.loads(proc.stdout)==result
    rejected=[]
    for label in ("split","objective"):
        c=json.loads(raw)
        node=next(n for n in c["proof"] if n["kind"]==label)
        if label=="split": node["cut"]=1000001
        else: node["bound"]["expected_upper"]="0"
        try:verify_integer(canonical(c),plan,trusted_sha256=trust)
        except OptimizationDenied:rejected.append(label)
        else:raise AssertionError("forged certificate accepted")
    report=dict(synthetic=True,python=sys.version.split()[0],model_sha256=trust,certificate_bytes=len(raw),solve_seconds=round(solve,6),verify_seconds=round(verify,6),independent_process_verified=True,tamper_rejected=rejected,**result)
    args.output.write_bytes((json.dumps(report,indent=2)+"\n").encode())
    print(json.dumps(report,indent=2))


if __name__=="__main__":main()
