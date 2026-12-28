"""Reproduce large-space exact proof and independently check it in a fresh process."""
import argparse
import json
from pathlib import Path
import platform
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

from kvz_capabilities import canonical,sha256
from kvz_optimize import solve_optimization
from kvz_optimize_verify import OptimizationDenied,seal_optimization,verify_optimization
from optimization_example import fixture


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path)
    args=p.parse_args()
    approval=seal_optimization(fixture());h=sha256(approval)
    start=time.perf_counter()
    proof=solve_optimization(approval,trusted_sha256=h)
    solve_ms=round((time.perf_counter()-start)*1000,3)
    result=json.loads(proof)
    assert result["winner"]["mask"]==255 and result["summary"]["tree_nodes"]==65
    start=time.perf_counter()
    checked=verify_optimization(proof,approval,trusted_sha256=h)
    verify_ms=round((time.perf_counter()-start)*1000,3)
    with TemporaryDirectory() as folder:
        root=Path(folder);a=root/"approval";p=root/"proof"
        a.write_bytes(approval);p.write_bytes(proof)
        code="""import sys,json
from pathlib import Path
from kvz_optimize_verify import verify_optimization
out=verify_optimization(Path(sys.argv[1]).read_bytes(),Path(sys.argv[2]).read_bytes(),trusted_sha256=sys.argv[3])
assert 'kvz_optimize' not in sys.modules and 'kivrenza' not in sys.modules
print(json.dumps(out))
"""
        independently=json.loads(subprocess.check_output([sys.executable,"-B","-c",code,
                    str(p),str(a),h],cwd=Path(__file__).resolve().parent,text=True))
    assert checked==independently
    forged=json.loads(proof)
    next(x for x in forged["proof"] if x["reason"]=="objective")["bound"]["maximin_upper"]="999"
    try:
        verify_optimization(canonical(forged),approval,trusted_sha256=h)
        raise AssertionError("forged bound accepted")
    except OptimizationDenied as exc:assert exc.code=="invalid_objective_bound"
    out=dict(platform=platform.system(),python=platform.python_version(),
             approval_sha256=h,certificate_sha256=sha256(proof),certificate_bytes=len(proof),
             winner=result["winner"],summary=result["summary"],solve_ms=solve_ms,verify_ms=verify_ms,
             independent_process_without_solver_or_interpreter=True,
             fabricated_bound="rejected",verified=checked)
    raw=json.dumps(out,indent=2)+"\n"
    if args.output:
        with args.output.open("x",encoding="utf8") as f:f.write(raw)
    print(raw)


if __name__=="__main__":main()
