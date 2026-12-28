"""Independent checker for decomposed integer optimization and frontier composition."""
from dataclasses import dataclass
from fractions import Fraction
import json
import time

from kvz_capabilities import CapabilityDenied, _json, canonical, sha256
from kvz_integer_verify import (ExactIntegerModel, approved, size, dot, Deadline,
    OptimizationDenied, require, MAX_PLAN, MAX_PROOF)

CERTIFICATE = "kivrenza.decomposition-proof/1"
MAX_FRONTIER = 512


@dataclass(frozen=True)
class Point:
    x: tuple
    effects: tuple
    cost: Fraction
    expected: Fraction


def dominates(p, q):
    """Replacement is safe for every possible completion and all objectives."""
    return (p.cost <= q.cost and all(a >= b for a,b in zip(p.effects,q.effects))
            and (p.expected > q.expected or p.cost < q.cost or p.x <= q.x))


class Part:
    def __init__(self, model, indexes, rows):
        self.model = model
        self.indexes = tuple(indexes)
        self.names = tuple(model.names[i] for i in indexes)
        self.initial = tuple(model.initial[i] for i in indexes)
        self.rows = {k:(tuple(a[i] for i in indexes),b) for k,a,b in rows}
        self.costs = tuple(model.costs[i] for i in indexes)
        self.gains = tuple(tuple(g[i] for i in indexes) for g in model.gains[:-1])

    def point(self, x):
        effects = tuple(dot(g,x) for g in self.gains)
        return Point(x,effects,dot(self.costs,x),dot(self.model.weights,effects))

    def optimistic(self, box):
        effects = tuple(dot(g,tuple(hi if a > 0 else lo for a,(lo,hi) in zip(g,box))) for g in self.gains)
        x = tuple(lo for lo,_ in box)
        return Point(x,effects,dot(self.costs,x),dot(self.model.weights,effects))

    def conflict(self, box, row):
        a,b=self.rows[row]
        return dot(a,tuple(lo if c >= 0 else hi for c,(lo,hi) in zip(a,box))) > b

    def feasible(self, x):
        return all(dot(a,x)<=b for a,b in self.rows.values())

    def children(self, box, node):
        require(set(node)=={"kind","variable","cut","first"} and node["variable"] in self.names
                and type(node["cut"]) is int and node["first"] in ("lower","upper"),"invalid_component_split")
        i=self.names.index(node["variable"]);lo,hi=box[i];cut=node["cut"]
        require(lo<=cut<hi,"invalid_component_split")
        l=box[:i]+((lo,cut),)+box[i+1:]
        h=box[:i]+((cut+1,hi),)+box[i+1:]
        return (l,h) if node["first"]=="lower" else (h,l)


def decompose(model):
    """Connected components of supports of explicit resource rows only.

    Shared budget and robust floors are intentionally global interfaces.
    Empty-support rows are assigned to the first component.
    """
    n=len(model.names)
    parent=list(range(n))
    def root(i):
        while i!=parent[i]:i=parent[i]
        return i
    rows=model.rows[1:]
    for _,a,_ in rows:
        support=[i for i,c in enumerate(a) if c]
        if support:
            first=root(support[0])
            for i in support[1:]:parent[root(i)]=first
    groups={}
    for i in range(n):groups.setdefault(root(i),[]).append(i)
    groups=sorted(groups.values(),key=lambda g:g[0])
    parts=[]
    for pos,g in enumerate(groups):
        local=[row for row in rows if any(row[1][i] for i in g) or pos==0 and not any(row[1])]
        # A local resource row may not mention an outside variable.
        require(all(not any(c for i,c in enumerate(a) if i not in g) for _,a,_ in local),"decomposition_invariant")
        parts.append(Part(model,g,local))
    return parts


def merge_layout(left,right):
    idx=tuple(sorted(left+right))
    lookup={k:i for i,k in enumerate(left+right)}
    return idx,tuple(lookup[k] for k in idx)


def merge(p,q,layout):
    x=p.x+q.x
    return Point(tuple(x[i] for i in layout),tuple(a+b for a,b in zip(p.effects,q.effects)),
                 p.cost+q.cost,p.expected+q.expected)


def zero(model):
    return Point((),tuple(Fraction(0) for _ in model.ids),Fraction(0),Fraction(0))


class Meter:
    def __init__(self,limits,deadline):
        self.limits=limits;self.deadline=deadline;self.work=0;self.bytes=0

    def charge(self,n=1):
        self.deadline.check();self.work+=n
        require(self.work<=self.limits["max_nodes"],"decomposition_node_limit")

    def record(self,obj):
        self.bytes+=len(canonical(obj))
        require(self.bytes<=self.limits["max_proof_bytes"],"decomposition_proof_limit")


def read_frontier(raw, view, meter, local=False):
    require(isinstance(raw,list) and len(raw)<=MAX_FRONTIER,"decomposition_frontier_limit")
    points=[]
    for x in raw:
        meter.deadline.check()
        require(isinstance(x,list) and len(x)==len(view.initial) and all(type(v) is int and lo<=v<=hi for v,(lo,hi) in zip(x,view.initial)),"invalid_frontier_point")
        t=tuple(x)
        require(not points or points[-1].x<t,"invalid_frontier_order")
        require(not local or view.feasible(t),"infeasible_frontier_point")
        p=view.point(t)
        for q in points:
            meter.deadline.check()
            require(not dominates(p,q) and not dominates(q,p),"dominated_frontier_point")
        points.append(p)
    return points


def verify_local(part, record, meter):
    require(isinstance(record,dict) and set(record)=={"variables","frontier","proof"} and record["variables"]==list(part.names),"invalid_component")
    points=read_frontier(record["frontier"],part,meter,local=True)
    proof=record["proof"]
    require(isinstance(proof,list) and proof,"invalid_component_proof")
    stack=[part.initial];covered=ruled_out=0
    for node in proof:
        meter.charge()
        require(stack and isinstance(node,dict) and isinstance(node.get("kind"),str),"invalid_component_partition")
        box=stack.pop();kind=node["kind"]
        if kind=="split":
            stack.extend(reversed(part.children(box,node)))
        elif kind=="conflict":
            require(set(node)=={"kind","row"} and isinstance(node["row"],str) and node["row"] in part.rows and part.conflict(box,node["row"]),"invalid_component_conflict")
            ruled_out+=size(box)
        elif kind=="cover":
            require(set(node)=={"kind","witness"} and type(node["witness"]) is int and 0<=node["witness"]<len(points)
                    and dominates(points[node["witness"]],part.optimistic(box)),"invalid_component_cover")
            covered+=size(box)
        else:raise OptimizationDenied("invalid_component_node")
    require(not stack and covered+ruled_out==size(part.initial),"invalid_component_partition")
    return points,dict(assignments=size(part.initial),proof_nodes=len(proof),frontier=len(points),covered=covered,ruled_out=ruled_out)


def stage_view(model,indexes):
    return Part(model,indexes,[])


def verify_stage(model, left, left_ids, right, part, record, meter):
    require(isinstance(record,dict) and set(record)=={"frontier","coverage"},"invalid_composition_stage")
    ids,layout=merge_layout(left_ids,part.indexes)
    points=read_frontier(record["frontier"],stage_view(model,ids),meter)
    pairs=len(left)*len(right)
    coverage=record["coverage"]
    require(isinstance(coverage,list) and len(coverage)==pairs,"invalid_composition_coverage")
    actual=set();cursor=0;over=0
    budget=model.rows[0][2]
    for a in left:
        for b in right:
            meter.charge()
            p=merge(a,b,layout)
            w=coverage[cursor];cursor+=1
            require(type(w) is int,"invalid_composition_witness")
            if p.cost>budget:
                require(w==-1,"invalid_budget_exclusion");over+=1
            else:
                actual.add(p.x)
                require(0<=w<len(points) and dominates(points[w],p),"invalid_composition_witness")
    require(all(p.x in actual for p in points),"unrealized_composition_point")
    return points,ids,dict(pairs=pairs,frontier=len(points),over_budget=over)


def winner(model,points):
    best=None
    for p in points:
        if model.feasible(p.x) and (best is None or model.score(p.x)>model.score(best)):
            best=p.x
    return best


def statistics(model,local,stages,meter):
    return dict(assignments=size(model.initial),components=len(local),component_stats=local,
                composition_stats=stages,local_proof_nodes=sum(r["proof_nodes"] for r in local),
                composition_pairs=sum(r["pairs"] for r in stages),work_records=meter.work,
                final_frontier=stages[-1]["frontier"])


def verify_decomposition(raw,approval,*,trusted_sha256,cancel_event=None):
    start=time.monotonic()
    obj=approved(approval,trusted_sha256)
    limits=obj["limits"];deadline=Deadline(start,limits["timeout_ms"],cancel_event)
    require(type(raw) is bytes and 0<len(raw)<=limits["max_proof_bytes"],"decomposition_proof_limit")
    deadline.check()
    try:
        cert=_json(raw)
        require(canonical(cert)==raw,"invalid_decomposition_proof")
    except (CapabilityDenied,ValueError,TypeError,RecursionError):
        raise OptimizationDenied("invalid_decomposition_proof") from None
    require(isinstance(cert,dict) and set(cert)=={"schema","model_sha256","status","winner","components","stages","summary"}
            and cert["schema"]==CERTIFICATE and cert["model_sha256"]==trusted_sha256,"invalid_decomposition_proof")
    model=ExactIntegerModel(obj);parts=decompose(model);meter=Meter(limits,deadline)
    components,stages=cert["components"],cert["stages"]
    require(isinstance(components,list) and isinstance(stages,list) and len(components)==len(stages)==len(parts),"invalid_component_count")
    left=[zero(model)];ids=();local_stats=[];stage_stats=[]
    for part,record,stage in zip(parts,components,stages):
        points,stats=verify_local(part,record,meter);local_stats.append(stats)
        left,ids,stats=verify_stage(model,left,ids,points,part,stage,meter);stage_stats.append(stats)
    require(ids==tuple(range(len(model.names))),"decomposition_invariant")
    best=winner(model,left)
    status="optimal" if best is not None else "infeasible"
    witness=model.witness(best) if best is not None else None
    require(cert["status"]==status and canonical(cert["winner"])==canonical(witness),"invalid_global_winner")
    stats=statistics(model,local_stats,stage_stats,meter)
    require(canonical(cert["summary"])==canonical(stats),"invalid_decomposition_summary")
    deadline.check()
    return dict(verified=True,status=status,certificate_sha256=sha256(raw),winner=witness,summary=stats)


def main():
    import argparse
    from pathlib import Path
    from kvz_capabilities import _read
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("approval",type=Path);p.add_argument("certificate",type=Path)
    p.add_argument("--trust-sha256",required=True)
    a=p.parse_args()
    try:
        print(json.dumps(verify_decomposition(_read(a.certificate,MAX_PROOF),_read(a.approval,MAX_PLAN),trusted_sha256=a.trust_sha256),indent=2))
    except (OptimizationDenied,CapabilityDenied,ValueError,OSError) as exc:p.error(str(exc))


if __name__=="__main__":main()
