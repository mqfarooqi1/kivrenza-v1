"""Proof-producing multi-level elimination forest and conditioned frontier messages."""
import argparse
from itertools import combinations
import json
from pathlib import Path
import time

from kvz_capabilities import CapabilityDenied,_json,_read,canonical,sha256
from kvz_integer_verify import seal_integer
from kvz_decompose import search_part,compose,insert,covering
from kvz_junction_verify import (CERTIFICATE,MAX_PLAN,MAX_PROOF,MAX_WIDTH,MAX_CONTEXTS,MAX_INTERNAL_VALUES,
    ExactIntegerModel,Part,approved,Deadline,Meter,size,graph,remove,domain,assignments,forest,
    fixed_values,branch_exclusion,context_key,leaf,statistics,counters,zero,winner,
    OptimizationDenied,require,verify_junction)


def elimination_order(model,deadline):
    edges=graph(model);order=[];pending=[]
    while edges:
        deadline.check()
        options=[]
        for v,neighbors in edges.items():
            s=tuple(sorted(neighbors))
            contexts=size(domain(model,s))
            internal=any(v in sep for sep in pending)
            if len(s)>MAX_WIDTH or contexts>MAX_CONTEXTS or internal and size(domain(model,(v,)))>MAX_INTERNAL_VALUES:continue
            fill=sum(j not in edges[i] for i,j in combinations(s,2))
            options.append((contexts,fill,len(s),v))
        require(options,"junction_no_bounded_order")
        v=min(options)[-1]
        pending=[s for s in pending if v not in s]
        sep=remove(edges,v)
        if sep:pending.append(sep)
        order.append(v)
    return tuple(order)


def union(candidates,meter):
    frontier=[]
    for p in candidates:
        meter.charge();frontier=insert(frontier,p,meter)
    frontier.sort(key=lambda p:p.x)
    coverage=[]
    for p in candidates:
        w=covering(frontier,p,meter.deadline)
        require(w is not None,"junction_dominance_invariant")
        coverage.append(w)
    record=dict(frontier=[list(p.x) for p in frontier],coverage=coverage)
    meter.record(record)
    return frontier,record


def solve_junction(approval,*,trusted_sha256,cancel_event=None):
    start=time.monotonic();obj=approved(approval,trusted_sha256)
    limits=obj["limits"];deadline=Deadline(start,limits["timeout_ms"],cancel_event);deadline.check()
    model=ExactIntegerModel(obj);order=elimination_order(model,deadline);bags,roots=forest(model,order)
    meter=Meter(limits,deadline);stats=counters();tables={};records=[]
    for v in order:
        bag=bags[v];table={};contexts=[]
        for ctx in assignments(domain(model,bag.separator)):
            meter.charge();stats["contexts"]+=1
            if not bag.children:
                frontier,proof,s=search_part(leaf(model,bag,ctx),meter)
                stats["leaf_proof_nodes"]+=s["proof_nodes"]
                entry=dict(context=list(ctx),leaf=proof)
            else:
                candidates=[];branches=[];own=Part(model,(v,),[])
                for (value,) in assignments(domain(model,(v,))):
                    meter.charge();stats["branches"]+=1
                    fixed=fixed_values(bag,ctx,value);p=own.point((value,))
                    denied=branch_exclusion(model,bag,fixed,p)
                    if denied is not None:
                        branch=dict(value=value,**denied);meter.record(branch)
                        branches.append(branch);stats["excluded_branches"]+=1;continue
                    left=[p];ids=(v,);stages=[]
                    for kid in bag.children:
                        child=bags[kid];right=tables[kid][context_key(child,fixed)]
                        left,ids,stage,s=compose(model,left,ids,right,child,meter)
                        stages.append(stage);stats["composition_pairs"]+=s["pairs"]
                        stats["peak_frontier"]=max(stats["peak_frontier"],len(left))
                    require(ids==bag.indexes,"junction_partition_invariant")
                    candidates.extend(left)
                    require(len(candidates)+meter.work<=limits["max_nodes"],"decomposition_node_limit")
                    branches.append(dict(value=value,kind="compose",stages=stages))
                    meter.record(dict(value=value,kind="compose"))
                frontier,merged=union(candidates,meter)
                stats["union_candidates"]+=len(candidates)
                entry=dict(context=list(ctx),branches=branches,union=merged)
            meter.record(list(ctx))
            stats["peak_frontier"]=max(stats["peak_frontier"],len(frontier))
            table[ctx]=frontier;contexts.append(entry)
        tables[v]=table
        records.append(dict(variable=model.names[v],separator=[model.names[i] for i in bag.separator],
                            children=[model.names[i] for i in bag.children],contexts=contexts))
    left=[zero(model)];ids=();root_stages=[]
    for r in roots:
        left,ids,stage,s=compose(model,left,ids,tables[r][()],bags[r],meter)
        root_stages.append(stage);stats["composition_pairs"]+=s["pairs"]
        stats["peak_frontier"]=max(stats["peak_frontier"],len(left))
    best=winner(model,left)
    raw=canonical(dict(schema=CERTIFICATE,model_sha256=trusted_sha256,
                       status="optimal" if best is not None else "infeasible",winner=model.witness(best) if best is not None else None,
                       order=[model.names[i] for i in order],bags=records,root_stages=root_stages,
                       summary=statistics(model,bags,roots,stats,meter)))
    require(len(raw)<=limits["max_proof_bytes"],"junction_proof_limit")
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
            raw=solve_junction(_read(a.approval,MAX_PLAN),trusted_sha256=a.trust_sha256)
            cert=json.loads(raw)
            result=dict(certificate_sha256=sha256(raw),status=cert["status"],winner=cert["winner"],summary=cert["summary"])
        else:result=verify_junction(_read(a.certificate,MAX_PROOF),_read(a.approval,MAX_PLAN),trusted_sha256=a.trust_sha256)
        if a.command!="verify":
            with a.out.open("xb") as f:f.write(raw)
        print(json.dumps(result,indent=2))
    except (OptimizationDenied,CapabilityDenied,ValueError,OSError) as exc:p.error(str(exc))


if __name__=="__main__":main()
