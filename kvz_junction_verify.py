"""Independent checker for hierarchical elimination-forest frontier certificates."""
from dataclasses import dataclass
from itertools import combinations,product
import json
import time

from kvz_capabilities import CapabilityDenied,_json,canonical,sha256
from kvz_decompose_verify import (ExactIntegerModel,Part,approved,Deadline,Meter,size,dot,
    verify_local,verify_stage,read_frontier,dominates,zero,winner,OptimizationDenied,require,
    MAX_PLAN,MAX_PROOF)

CERTIFICATE="kivrenza.junction-proof/1"
MAX_WIDTH=6
MAX_CONTEXTS=64
MAX_INTERNAL_VALUES=64


def graph(model):
    edges={i:set() for i in range(len(model.names))}
    for _,a,_ in model.rows[1:]:
        support=[i for i,v in enumerate(a) if v]
        for i,j in combinations(support,2):
            edges[i].add(j);edges[j].add(i)
    return edges


def remove(edges,v):
    """Eliminate v, completing its remaining neighbours to a clique."""
    sep=tuple(sorted(edges[v]))
    for i,j in combinations(sep,2):
        edges[i].add(j);edges[j].add(i)
    for i in sep:edges[i].remove(v)
    del edges[v]
    return sep


def domain(model,ids):
    return tuple(model.initial[i] for i in ids)


def assignments(box):
    return product(*(range(lo,hi+1) for lo,hi in box))


@dataclass(frozen=True)
class Bag:
    variable:int
    separator:tuple
    children:tuple
    indexes:tuple
    rows:tuple
    depth:int


def forest(model,order):
    """Derive the entire elimination forest from an approved row graph."""
    n=len(model.names)
    require(len(order)==n and set(order)==set(range(n)),"invalid_elimination_order")
    rank={v:i for i,v in enumerate(order)}
    edges=graph(model);seps={};children={i:[] for i in order};roots=[]
    for v in order:
        s=remove(edges,v);seps[v]=s
        require(len(s)<=MAX_WIDTH and size(domain(model,s))<=MAX_CONTEXTS,"junction_width_limit")
        if s:children[min(s,key=rank.get)].append(v)
        else:roots.append(v)
    owned={v:[] for v in order}
    for row in model.rows[1:]:
        support=[i for i,a in enumerate(row[1]) if a]
        v=min(support,key=rank.get) if support else order[0]
        require(set(support)<={v,*seps[v]},"junction_row_ownership")
        owned[v].append(row)
    bags={}
    for v in order:
        ch=tuple(children[v])
        require(not ch or size(domain(model,(v,)))<=MAX_INTERNAL_VALUES,"junction_internal_domain_limit")
        ids={v}
        for kid in ch:
            b=bags[kid]
            require(set(b.separator)<={v,*seps[v]} and not ids.intersection(b.indexes),"junction_running_intersection")
            ids.update(b.indexes)
        require(not ids.intersection(seps[v]),"junction_running_intersection")
        bags[v]=Bag(v,seps[v],ch,tuple(sorted(ids)),tuple(owned[v]),1+max((bags[k].depth for k in ch),default=0))
    all_ids=[i for r in roots for i in bags[r].indexes]
    require(sorted(all_ids)==list(range(n)),"junction_partition_invariant")
    return bags,tuple(roots)


def leaf(model,bag,ctx):
    shifted=[(k,a,b-dot(tuple(a[i] for i in bag.separator),ctx)) for k,a,b in bag.rows]
    return Part(model,(bag.variable,),shifted)


def fixed_values(bag,ctx,value):
    fixed=dict(zip(bag.separator,ctx))
    fixed[bag.variable]=value
    return fixed


def branch_exclusion(model,bag,fixed,point):
    if point.cost>model.rows[0][2]:return {"kind":"exclude","reason":"budget"}
    for k,a,b in bag.rows:
        if sum(a[i]*v for i,v in fixed.items())>b:return {"kind":"exclude","reason":"row","row":k}
    return None


def context_key(bag,fixed):
    return tuple(fixed[i] for i in bag.separator)


def verify_union(model,bag,candidates,record,meter):
    require(isinstance(record,dict) and set(record)=={"frontier","coverage"},"invalid_junction_union")
    points=read_frontier(record["frontier"],Part(model,bag.indexes,[]),meter)
    coverage=record["coverage"]
    require(isinstance(coverage,list) and len(coverage)==len(candidates),"invalid_junction_union_coverage")
    actual=set()
    for p,w in zip(candidates,coverage):
        meter.charge()
        actual.add(p.x)
        require(type(w) is int and 0<=w<len(points) and dominates(points[w],p),"invalid_junction_union_witness")
    require(all(p.x in actual for p in points),"unrealized_junction_point")
    return points


def statistics(model,bags,roots,counts,meter):
    return dict(assignments=size(model.initial),bags=len(bags),root_messages=len(roots),
                induced_width=max(len(b.separator) for b in bags.values()),
                tree_depth=max(bags[r].depth for r in roots),
                **counts,work_records=meter.work)


def counters():
    return dict(contexts=0,leaf_proof_nodes=0,branches=0,excluded_branches=0,
                composition_pairs=0,union_candidates=0,peak_frontier=0)


def verify_junction(raw,approval,*,trusted_sha256,cancel_event=None):
    start=time.monotonic();obj=approved(approval,trusted_sha256)
    limits=obj["limits"];deadline=Deadline(start,limits["timeout_ms"],cancel_event)
    require(type(raw) is bytes and 0<len(raw)<=limits["max_proof_bytes"],"junction_proof_limit")
    deadline.check()
    try:
        cert=_json(raw)
        require(canonical(cert)==raw,"invalid_junction_proof")
    except (CapabilityDenied,ValueError,TypeError,RecursionError):
        raise OptimizationDenied("invalid_junction_proof") from None
    require(isinstance(cert,dict) and set(cert)=={"schema","model_sha256","status","winner","order","bags","root_stages","summary"}
            and cert["schema"]==CERTIFICATE and cert["model_sha256"]==trusted_sha256,"invalid_junction_proof")
    model=ExactIntegerModel(obj);names=cert["order"]
    require(isinstance(names,list) and len(names)==len(model.names)
            and all(isinstance(k,str) and k in model.names for k in names) and len(set(names))==len(names),"invalid_elimination_order")
    order=tuple(model.names.index(k) for k in names)
    bags,roots=forest(model,order)
    meter=Meter(limits,deadline);stats=counters();tables={}
    records=cert["bags"]
    require(isinstance(records,list) and len(records)==len(order),"invalid_junction_bags")
    for v,record in zip(order,records):
        bag=bags[v];ctx_domain=domain(model,bag.separator)
        require(isinstance(record,dict) and set(record)=={"variable","separator","children","contexts"}
                and record["variable"]==model.names[v] and record["separator"]==[model.names[i] for i in bag.separator]
                and record["children"]==[model.names[i] for i in bag.children] and isinstance(record["contexts"],list)
                and len(record["contexts"])==size(ctx_domain),"invalid_junction_bag")
        table={}
        for ctx,entry in zip(assignments(ctx_domain),record["contexts"]):
            meter.charge();stats["contexts"]+=1
            require(isinstance(entry,dict) and canonical(entry.get("context"))==canonical(list(ctx)),"invalid_junction_context")
            if not bag.children:
                require(set(entry)=={"context","leaf"},"invalid_junction_leaf")
                frontier,s=verify_local(leaf(model,bag,ctx),entry["leaf"],meter)
                stats["leaf_proof_nodes"]+=s["proof_nodes"]
            else:
                require(set(entry)=={"context","branches","union"} and isinstance(entry["branches"],list)
                        and len(entry["branches"])==size(domain(model,(v,))),"invalid_junction_branches")
                candidates=[];own=Part(model,(v,),[])
                for (value,),branch in zip(assignments(domain(model,(v,))),entry["branches"]):
                    meter.charge();stats["branches"]+=1
                    require(isinstance(branch,dict) and canonical(branch.get("value"))==canonical(value),"invalid_junction_branch")
                    fixed=fixed_values(bag,ctx,value)
                    p=own.point((value,));denied=branch_exclusion(model,bag,fixed,p)
                    if denied is not None:
                        require(canonical(branch)==canonical(dict(value=value,**denied)),"invalid_junction_exclusion")
                        stats["excluded_branches"]+=1;continue
                    require(set(branch)=={"value","kind","stages"} and branch["kind"]=="compose"
                            and isinstance(branch["stages"],list) and len(branch["stages"])==len(bag.children),"invalid_junction_branch")
                    left=[p];ids=(v,)
                    for kid,stage in zip(bag.children,branch["stages"]):
                        child=bags[kid];right=tables[kid][context_key(child,fixed)]
                        left,ids,s=verify_stage(model,left,ids,right,child,stage,meter)
                        stats["composition_pairs"]+=s["pairs"];stats["peak_frontier"]=max(stats["peak_frontier"],len(left))
                    require(ids==bag.indexes,"junction_partition_invariant")
                    candidates.extend(left)
                    require(len(candidates)+meter.work<=limits["max_nodes"],"decomposition_node_limit")
                frontier=verify_union(model,bag,candidates,entry["union"],meter)
                stats["union_candidates"]+=len(candidates)
            table[ctx]=frontier;stats["peak_frontier"]=max(stats["peak_frontier"],len(frontier))
        tables[v]=table
    stages=cert["root_stages"]
    require(isinstance(stages,list) and len(stages)==len(roots),"invalid_junction_root")
    left=[zero(model)];ids=()
    for r,stage in zip(roots,stages):
        left,ids,s=verify_stage(model,left,ids,tables[r][()],bags[r],stage,meter)
        stats["composition_pairs"]+=s["pairs"];stats["peak_frontier"]=max(stats["peak_frontier"],len(left))
    require(ids==tuple(range(len(model.names))),"junction_partition_invariant")
    best=winner(model,left)
    status="optimal" if best is not None else "infeasible"
    witness=model.witness(best) if best is not None else None
    require(cert["status"]==status and canonical(cert["winner"])==canonical(witness),"invalid_global_winner")
    result=statistics(model,bags,roots,stats,meter)
    require(canonical(cert["summary"])==canonical(result),"invalid_junction_summary")
    deadline.check()
    return dict(verified=True,status=status,certificate_sha256=sha256(raw),winner=witness,summary=result)


def main():
    import argparse
    from pathlib import Path
    from kvz_capabilities import _read
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("approval",type=Path);p.add_argument("certificate",type=Path)
    p.add_argument("--trust-sha256",required=True)
    a=p.parse_args()
    try:print(json.dumps(verify_junction(_read(a.certificate,MAX_PROOF),_read(a.approval,MAX_PLAN),trusted_sha256=a.trust_sha256),indent=2))
    except (OptimizationDenied,CapabilityDenied,ValueError,OSError) as exc:p.error(str(exc))


if __name__=="__main__":main()
