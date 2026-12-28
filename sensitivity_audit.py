"""Audit a continuous certificate with a separate checker and fresh point solves."""
import argparse
from copy import deepcopy
from fractions import Fraction as F
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from time import perf_counter

from kvz_capabilities import canonical,sha256
from kvz_integer_verify import seal_integer
from kvz_junction import solve_junction
from kvz_junction_verify import verify_junction
from kvz_sensitivity import solve_sensitivity
from kvz_sensitivity_verify import seal_sensitivity


def interpolate(f,t):
    m=deepcopy(f["model"]);end=f["end"]
    def at(a,b):return str(F(a)+(F(b)-F(a))*t)
    m["budget"]=at(m["budget"],end["budget"])
    for s in m["scenarios"]:
        for k in ("baseline","floor"):s[k]=at(s[k],end["scenarios"][s["id"]][k])
    return m


def audit():
    f=json.loads(Path(__file__).with_name("sensitivity.example.json").read_bytes())
    a=seal_sensitivity(f);start=perf_counter();raw=solve_sensitivity(a,trusted_sha256=sha256(a))
    solve_seconds=perf_counter()-start
    with tempfile.TemporaryDirectory() as tmp:
        p=Path(tmp)/"plan";q=Path(tmp)/"proof";p.write_bytes(a);q.write_bytes(raw)
        start=perf_counter()
        checked=json.loads(subprocess.run([sys.executable,"-B","-m","kvz_sensitivity_verify",str(p),str(q),"--trust-sha256",sha256(a)],capture_output=True,text=True,check=True).stdout)
        verify_seconds=perf_counter()-start
    assert checked["verified"] and checked["certificate_sha256"]==sha256(raw)
    knots=checked["knots"];checks=[];start=perf_counter()
    for i,k in enumerate(knots):
        t=F(k["at"]);cases=[("point",t,k["point"])]
        if i+1<len(knots):cases.append(("open",(t+F(knots[i+1]["at"]))/2,k["open_after"]))
        for kind,t,expected in cases:
            plan=seal_integer(interpolate(f,t));trust=sha256(plan)
            cold=verify_junction(solve_junction(plan,trusted_sha256=trust),plan,trusted_sha256=trust)
            if expected is None:assert cold["status"]=="infeasible"
            else:
                assert cold["status"]=="optimal" and cold["winner"]["values"]==expected["values"]
                line=expected["maximin_affine"]
                assert F(cold["winner"]["maximin"])==F(line["intercept"])+F(line["slope"])*t
            checks.append(dict(cell=kind,t=str(t),status=cold["status"],maximin=cold["winner"]["maximin"] if cold["winner"] else None))
    cold_seconds=perf_counter()-start
    return dict(synthetic=True,parameter="t in [0,1]",summary=checked["summary"],proof_bytes=len(raw),
                junction_bytes=len(canonical(json.loads(raw)["junction"])),
                solve_seconds=round(solve_seconds,6),isolated_verify_seconds=round(verify_seconds,6),
                cold_checks_seconds=round(cold_seconds,6),cold_checks=checks,knots=[k["at"] for k in knots],
                note="Cold solves are validation samples; continuous correctness is established by the independent exact inequality checker. Timing is a synthetic single run, not a performance guarantee.")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    result=json.dumps(audit(),indent=2)+"\n";a.output.write_text(result,encoding="utf8");print(result)
