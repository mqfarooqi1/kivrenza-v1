"""Reproduce robust selection, alternate preferences and infeasibility evidence."""
import argparse
import copy
import json
from pathlib import Path
import platform
import subprocess
import sys
from tempfile import TemporaryDirectory

from kvz_capabilities import canonical,sha256
from kvz_counterfactual import seal_experiment,run_experiment
from kvz_decision import seal_decision,synthesize_decision,verify_decision,DecisionDenied
from decision_example import fixture


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path)
    args=p.parse_args()
    before,after,spec,decision=fixture()
    approval=seal_experiment(before,after,spec)
    experiment=run_experiment(approval,before,after,trusted_sha256=sha256(approval))
    def solve(spec):
        policy=seal_decision(approval,spec)
        cert=synthesize_decision(policy,approval,experiment,before,after,trusted_sha256=sha256(policy))
        return policy,cert,json.loads(cert)
    policy,cert,robust=solve(decision)
    assert robust["selected_mask"]==2 and robust["pareto_frontier"]==[0,2,3]
    alternative=copy.deepcopy(decision);alternative["objectives"]=["expected_margin","min_cost"]
    alt_policy,alt_cert,expected=solve(alternative)
    assert expected["selected_mask"]==3
    assert verify_decision(alt_cert,alt_policy,approval,experiment,before,after,
                            trusted_sha256=sha256(alt_policy))["verified"]
    impossible=copy.deepcopy(decision);impossible["constraints"]["min_margin"]="20"
    bad_policy,bad_cert,infeasible=solve(impossible)
    assert infeasible["status"]=="infeasible" and infeasible["selected_mask"] is None
    assert verify_decision(bad_cert,bad_policy,approval,experiment,before,after,
                            trusted_sha256=sha256(bad_policy))["verified"]
    with TemporaryDirectory() as folder:
        root=Path(folder)
        for side,ep in (("before",before),("after",after)):
            (root/(side+".plan")).write_bytes(ep.plan)
            for name,raw in ep.assets.items():
                (root/(side+"-"+name)).write_bytes(raw)
        for name,raw in (("policy",policy),("approval",approval),("experiment",experiment),("cert",cert)):
            (root/name).write_bytes(raw)
        code="""import sys,json
from pathlib import Path
from kvz_counterfactual import Endpoint
from kvz_decision import verify_decision
root=Path(sys.argv[1]);names=json.loads(sys.argv[2])
def ep(side):
    return Endpoint((root/(side+'.plan')).read_bytes(),{k:(root/(side+'-'+k)).read_bytes() for k in names})
out=verify_decision(*( (root/name).read_bytes() for name in ('cert','policy','approval','experiment')),ep('before'),ep('after'),trusted_sha256=sys.argv[3])
assert 'kivrenza' not in sys.modules
print(json.dumps(out))
"""
        checked=json.loads(subprocess.check_output([sys.executable,"-B","-c",code,str(root),
                    json.dumps(list(before.assets)),sha256(policy)],cwd=Path(__file__).resolve().parent,text=True))
    assert checked["verified"] and checked["certificate_sha256"]==sha256(cert)
    forged=json.loads(cert);forged["selected_mask"]=3
    try:
        verify_decision(canonical(forged),policy,approval,experiment,before,after,trusted_sha256=sha256(policy))
        raise AssertionError("forged selection accepted")
    except DecisionDenied as exc:assert exc.code=="decision_certificate_mismatch"
    result=dict(platform=platform.system(),python=platform.python_version(),
        policy=json.loads(policy),robust=robust,expected_value_policy=json.loads(alt_policy),
        expected_value=expected,infeasible_policy=json.loads(bad_policy),infeasible=infeasible,
        verification=checked,independent_process_without_interpreter=True,forged_selection="rejected")
    raw=json.dumps(result,indent=2)+"\n"
    if args.output:
        with args.output.open("x",encoding="utf8") as f:f.write(raw)
    print(raw)


if __name__=="__main__":main()
