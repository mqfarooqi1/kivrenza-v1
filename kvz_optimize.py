"""Proof-producing branch-and-bound over approved robust binary models."""
import argparse
import json
from pathlib import Path
import time

from kvz_capabilities import CapabilityDenied,_json,_read,canonical,sha256
from kvz_optimize_verify import (OptimizationDenied,Deadline,ExactModel,MAX_PLAN,MAX_PROOF,
    CERTIFICATE,approved_model,seal_optimization,verify_optimization,proof_summary,require)


def solve_optimization(approval,*,trusted_sha256,cancel_event=None):
    start=time.monotonic()
    obj=approved_model(approval,trusted_sha256)
    deadline=Deadline(start,obj["limits"]["timeout_ms"],cancel_event)
    model=ExactModel(obj)
    incumbent=None;proof=[];visited=0;proof_bytes=0
    limits=obj["limits"]

    def terminal(node):
        nonlocal proof_bytes
        proof_bytes+=len(canonical(node))
        require(proof_bytes<=limits["max_proof_bytes"],"optimization_proof_limit")
        proof.append(node)

    def search(path,state):
        nonlocal incumbent,visited
        deadline.check()
        visited+=1
        require(visited<=limits["max_nodes"],"optimization_node_limit")
        if state.cost>model.budget:
            terminal(dict(prefix=path,reason="budget"));return
        upper,score,payload=model.bounds(state)
        j=model.floor_failure(upper)
        if j is not None:
            terminal(dict(prefix=path,reason="floor",scenario=model.ids[j],upper=str(upper[j])));return
        if incumbent is not None and score<=model.score(incumbent):
            terminal(dict(prefix=path,reason="objective",bound=payload));return
        if state.depth==model.n:
            if model.feasible(state) and (incumbent is None or model.score(state)>model.score(incumbent)):
                incumbent=state
            terminal(dict(prefix=path,reason="leaf"));return
        # Branch preference affects search cost, never proof validity.
        choices=(True,False) if model.expected_effects[state.depth]>0 else (False,True)
        for on in choices:
            search(path+("1" if on else "0"),model.step(state,on))

    search("",model.initial())
    proof.sort(key=lambda node:node["prefix"])
    summary=proof_summary(proof,model.n)
    require(summary["tree_nodes"]==visited,"optimization_tree_invariant")
    raw=canonical(dict(schema=CERTIFICATE,model_sha256=trusted_sha256,
        status="optimal" if incumbent is not None else "infeasible",
        winner=model.witness(incumbent) if incumbent is not None else None,proof=proof,summary=summary))
    require(len(raw)<=limits["max_proof_bytes"],"optimization_proof_limit")
    deadline.check()
    return raw


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    sub=ap.add_subparsers(dest="command",required=True)
    s=sub.add_parser("seal");s.add_argument("model",type=Path);s.add_argument("--out",type=Path,required=True)
    for command in ("solve","verify"):
        p=sub.add_parser(command)
        p.add_argument("approval",type=Path);p.add_argument("--trust-sha256",required=True)
        if command=="solve":p.add_argument("--out",type=Path,required=True)
        else:p.add_argument("certificate",type=Path)
    args=ap.parse_args()
    try:
        if args.command=="seal":
            raw=seal_optimization(_json(_read(args.model,MAX_PLAN)))
            result=dict(model_sha256=sha256(raw),approval=json.loads(raw))
        elif args.command=="solve":
            raw=solve_optimization(_read(args.approval,MAX_PLAN),trusted_sha256=args.trust_sha256)
            obj=json.loads(raw)
            result=dict(certificate_sha256=sha256(raw),status=obj["status"],winner=obj["winner"],summary=obj["summary"])
        else:
            result=verify_optimization(_read(args.certificate,MAX_PROOF),_read(args.approval,MAX_PLAN),
                                       trusted_sha256=args.trust_sha256)
        if args.command!="verify":
            with args.out.open("xb") as f:f.write(raw)
        print(json.dumps(result,indent=2))
    except (OptimizationDenied,CapabilityDenied,ValueError,OSError) as exc:
        ap.error(str(exc))


if __name__=="__main__":main()
