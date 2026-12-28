"""Reproducible factorial experiment and independent fresh-process verifier."""
import argparse
import json
from pathlib import Path
import platform
import subprocess
import sys
from tempfile import TemporaryDirectory

from kvz_capabilities import canonical,sha256
from kvz_counterfactual import seal_experiment,run_experiment,verify_experiment,ExperimentDenied
from counterfactual_example import fixture


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path)
    args=p.parse_args()
    before,after,spec,_=fixture()
    approval=seal_experiment(before,after,spec);h=sha256(approval)
    certificate=run_experiment(approval,before,after,trusted_sha256=h)
    result=json.loads(certificate)
    assert [r["margin"] for r in result["scenarios"]]==["4","2","2","-2"]
    assert result["attribution"]["shapley"]=={"data":"-3","program":"-3"}
    assert result["attribution"]["minimal_flip_sets"]==[["data","program"]]
    with TemporaryDirectory() as folder:
        root=Path(folder)
        for side,ep in (("before",before),("after",after)):
            (root/(side+".plan")).write_bytes(ep.plan)
            for name,raw in ep.assets.items():
                (root/(side+"-"+name)).write_bytes(raw)
        (root/"approval.json").write_bytes(approval)
        (root/"certificate.json").write_bytes(certificate)
        code="""import sys,json
from pathlib import Path
from kvz_counterfactual import Endpoint,verify_experiment
root=Path(sys.argv[1]);names=json.loads(sys.argv[2])
def ep(side):
    return Endpoint((root/(side+'.plan')).read_bytes(),{k:(root/(side+'-'+k)).read_bytes() for k in names})
out=verify_experiment((root/'certificate.json').read_bytes(),(root/'approval.json').read_bytes(),ep('before'),ep('after'),trusted_sha256=sys.argv[3])
assert 'kivrenza' not in sys.modules
print(json.dumps(out))
"""
        checked=json.loads(subprocess.check_output([sys.executable,"-B","-c",code,str(root),
                     json.dumps(list(before.assets)),h],cwd=Path(__file__).resolve().parent,text=True))
    assert checked["verified"] and checked["certificate_sha256"]==sha256(certificate)
    forged=json.loads(certificate);forged["attribution"]["effects"][-1]["effect"]="0"
    try:
        verify_experiment(canonical(forged),approval,before,after,trusted_sha256=h)
        raise AssertionError("forged interaction accepted")
    except ExperimentDenied as exc:assert exc.code=="experiment_certificate_mismatch"
    output=dict(platform=platform.system(),python=platform.python_version(),
                approval=json.loads(approval),certificate=result,verification=checked,
                independent_process_without_interpreter=True,forged_interaction="rejected")
    raw=json.dumps(output,indent=2)+"\n"
    if args.output:
        with args.output.open("x",encoding="utf8") as f:f.write(raw)
    print(raw)


if __name__=="__main__":main()
