"""Proof-producing component frontier search and exact global composition."""
import argparse
import json
from pathlib import Path
import time

from kvz_capabilities import CapabilityDenied,_json,_read,canonical,sha256
from kvz_integer_verify import seal_integer
from kvz_decompose_verify import (CERTIFICATE,MAX_FRONTIER,MAX_PLAN,MAX_PROOF,
    ExactIntegerModel,approved,Deadline,OptimizationDenied,require,verify_decomposition,
    decompose,dominates,merge_layout,merge,zero,Meter,size,winner,statistics)


def covering(frontier,p,deadline):
    for i,q in enumerate(frontier):
        deadline.check()
        if dominates(q,p):return i
    return None


def insert(frontier,p,meter):
    if covering(frontier,p,meter.deadline) is not None:return frontier
    survivors=[]
    for q in frontier:
        meter.deadline.check()
        if not dominates(p,q):survivors.append(q)
    survivors.append(p)
    require(len(survivors)<=MAX_FRONTIER,"decomposition_frontier_limit")
    return survivors


def search_part(part,meter):
    stack=[part.initial];proof=[];frontier=[];pending=[]
    covered=ruled_out=0
    while stack:
        meter.charge()
        box=stack.pop()
        conflict=next((k for k in part.rows if part.conflict(box,k)),None)
        if conflict is not None:
            node=dict(kind="conflict",row=conflict);ruled_out+=size(box)
        else:
            bound=part.optimistic(box)
            if covering(frontier,bound,meter.deadline) is not None or size(box)==1:
                if size(box)==1:
                    x=tuple(lo for lo,_ in box)
                    require(part.feasible(x),"component_leaf_invariant")
                    frontier=insert(frontier,part.point(x),meter)
                node=dict(kind="cover",witness=0)
                pending.append((node,bound));covered+=size(box)
            else:
                i=next(i for i,(lo,hi) in enumerate(box) if lo<hi)
                lo,hi=box[i]
                g=part.model.gains[-1][part.indexes[i]]
                node=dict(kind="split",variable=part.names[i],cut=(lo+hi)//2,first="upper" if g>0 else "lower")
                stack.extend(reversed(part.children(box,node)))
        meter.record(node)
        proof.append(node)
    frontier.sort(key=lambda p:p.x)
    for node,bound in pending:
        w=covering(frontier,bound,meter.deadline)
        require(w is not None,"component_dominance_invariant")
        node["witness"]=w
    require(covered+ruled_out==size(part.initial),"component_partition_invariant")
    record=dict(variables=list(part.names),frontier=[list(p.x) for p in frontier],proof=proof)
    meter.record(record["frontier"])
    stats=dict(assignments=size(part.initial),proof_nodes=len(proof),frontier=len(frontier),covered=covered,ruled_out=ruled_out)
    return frontier,record,stats


def compose(model,left,left_ids,right,part,meter):
    ids,layout=merge_layout(left_ids,part.indexes)
    frontier=[];pairs=len(left)*len(right);over=0
    require(meter.work+pairs<=meter.limits["max_nodes"],"decomposition_node_limit")
    for a in left:
        for b in right:
            meter.charge()
            p=merge(a,b,layout)
            if p.cost>model.rows[0][2]:over+=1
            else:frontier=insert(frontier,p,meter)
    frontier.sort(key=lambda p:p.x)
    coverage=[]
    for a in left:
        for b in right:
            meter.deadline.check()
            p=merge(a,b,layout)
            if p.cost>model.rows[0][2]:w=-1
            else:
                w=covering(frontier,p,meter.deadline)
                require(w is not None,"composition_dominance_invariant")
            coverage.append(w)
    record=dict(frontier=[list(p.x) for p in frontier],coverage=coverage)
    meter.record(record)
    return frontier,ids,record,dict(pairs=pairs,frontier=len(frontier),over_budget=over)


def solve_decomposition(approval,*,trusted_sha256,cancel_event=None):
    start=time.monotonic()
    obj=approved(approval,trusted_sha256)
    limits=obj["limits"];deadline=Deadline(start,limits["timeout_ms"],cancel_event)
    model=ExactIntegerModel(obj);parts=decompose(model);meter=Meter(limits,deadline)
    left=[zero(model)];ids=();components=[];stages=[];local_stats=[];stage_stats=[]
    for part in parts:
        right,record,stats=search_part(part,meter)
        components.append(record);local_stats.append(stats)
        left,ids,stage,stats=compose(model,left,ids,right,part,meter)
        stages.append(stage);stage_stats.append(stats)
    best=winner(model,left)
    raw=canonical(dict(schema=CERTIFICATE,model_sha256=trusted_sha256,
                       status="optimal" if best is not None else "infeasible",winner=model.witness(best) if best is not None else None,
                       components=components,stages=stages,summary=statistics(model,local_stats,stage_stats,meter)))
    require(len(raw)<=limits["max_proof_bytes"],"decomposition_proof_limit")
    deadline.check()
    return raw


def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="command",required=True)
    s=sub.add_parser("seal");s.add_argument("model",type=Path);s.add_argument("--out",type=Path,required=True)
    for command in ("solve","verify"):
        s=sub.add_parser(command);s.add_argument("approval",type=Path);s.add_argument("--trust-sha256",required=True)
        if command=="solve":s.add_argument("--out",type=Path,required=True)
        else:s.add_argument("certificate",type=Path)
    a=p.parse_args()
    try:
        if a.command=="seal":
            raw=seal_integer(_json(_read(a.model,MAX_PLAN)));result=dict(model_sha256=sha256(raw))
        elif a.command=="solve":
            raw=solve_decomposition(_read(a.approval,MAX_PLAN),trusted_sha256=a.trust_sha256)
            cert=json.loads(raw)
            result=dict(certificate_sha256=sha256(raw),status=cert["status"],winner=cert["winner"],summary=cert["summary"])
        else:
            result=verify_decomposition(_read(a.certificate,MAX_PROOF),_read(a.approval,MAX_PLAN),trusted_sha256=a.trust_sha256)
        if a.command!="verify":
            with a.out.open("xb") as f:f.write(raw)
        print(json.dumps(result,indent=2))
    except (OptimizationDenied,CapabilityDenied,ValueError,OSError) as exc:p.error(str(exc))


if __name__=="__main__":main()
