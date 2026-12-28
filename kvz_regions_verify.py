"""Standalone checker for exact two-parameter decision region certificates."""
from dataclasses import dataclass
from copy import deepcopy
from fractions import Fraction as F
import argparse
import json
from pathlib import Path
import time

from kvz_capabilities import CapabilityDenied,_json,_read,canonical,sha256
from kvz_integer_verify import normalise,seal_integer,ExactIntegerModel,_exact,dot
from kvz_junction_verify import verify_junction,Part,MAX_PLAN,MAX_PROOF,OptimizationDenied,require,Deadline,Meter
from kvz_repair_verify import Guard
from kvz_sensitivity_verify import exact_text
from kvz_region_geometry import (ZERO,ONE,CORNERS,value,sub,neg,roots,center,member,dimension,
                                 split,possible,satisfied,parse_line,vertices)

PLAN="kivrenza.region-plan/1"
CERTIFICATE="kivrenza.region-proof/1"
MAX_REGION_NODES=16384


def normalise_family(spec):
    require(isinstance(spec,dict) and set(spec)=={"model","slopes"},"invalid_region_family")
    model=normalise(spec["model"]);slopes=spec["slopes"]
    require(isinstance(slopes,dict) and set(slopes)=={"x","y"},"invalid_region_slopes")
    result={}
    for axis in ("x","y"):
        d=slopes[axis]
        require(isinstance(d,dict) and set(d)=={"budget","scenarios"} and isinstance(d["scenarios"],dict)
                and set(d["scenarios"])=={s["id"] for s in model["scenarios"]},"invalid_region_slope")
        scenarios={}
        for k,s in sorted(d["scenarios"].items()):
            require(isinstance(s,dict) and set(s)=={"baseline","floor"},"invalid_region_scenario")
            scenarios[k]={a:str(_exact(s[a])) for a in ("baseline","floor")}
        result[axis]=dict(budget=str(_exact(d["budget"])),scenarios=scenarios)
    budget=(F(model["budget"]),F(result["x"]["budget"]),F(result["y"]["budget"]))
    require(all(value(budget,p)>=0 for p in CORNERS),"region_negative_corner_budget")
    return dict(model=model,slopes=result)


def seal_regions(spec):
    raw=canonical(dict(schema=PLAN,family=normalise_family(spec)))
    require(len(raw)<=MAX_PLAN,"region_plan_limit")
    return raw


def approved_family(raw,trust):
    require(type(raw) is bytes and 0<len(raw)<=MAX_PLAN and isinstance(trust,str) and sha256(raw)==trust,"region_approval_mismatch")
    try:
        obj=_json(raw)
        require(isinstance(obj,dict) and set(obj)=={"schema","family"} and obj["schema"]==PLAN
                and seal_regions(obj["family"])==raw,"invalid_region_plan")
        return obj["family"]
    except (CapabilityDenied,ValueError,TypeError,KeyError,RecursionError):
        raise OptimizationDenied("invalid_region_plan") from None


def budget_line(family):
    return (F(family["model"]["budget"]),*(F(family["slopes"][axis]["budget"]) for axis in ("x","y")))


def policy_line(family,scenario,k):
    return (F(scenario[k]),*(F(family["slopes"][axis]["scenarios"][scenario["id"]][k]) for axis in ("x","y")))


def relaxed_plan(family):
    obj=deepcopy(family["model"]);obj["budget"]=str(max(value(budget_line(family),p) for p in CORNERS))
    for s in obj["scenarios"]:s.update(baseline="0",floor="0",require_positive=False)
    return seal_integer(obj)


@dataclass(frozen=True)
class Candidate:
    x:tuple
    lines:tuple
    rank:tuple
    requirements:tuple


def build_candidates(family,frontier,meter):
    m=ExactIntegerModel(family["model"]);budget=budget_line(family)
    ss=family["model"]["scenarios"]
    bases=[policy_line(family,s,"baseline") for s in ss]
    floors=[policy_line(family,s,"floor") for s in ss]
    part=Part(m,tuple(range(len(m.names))),[]);points=[]
    for x in frontier:
        meter.charge();p=part.point(tuple(x))
        lines=tuple((a+e,b,c) for (a,b,c),e in zip(bases,p.effects))
        req=[((budget[0]-p.cost,budget[1],budget[2]),False)]
        for line,floor,positive in zip(lines,floors,m.positive):
            meter.charge();req.append((sub(line,floor),False))
            if positive:req.append((line,True))
        points.append(Candidate(p.x,lines,(p.expected,-p.cost,tuple(-v for v in p.x)),tuple(req)))
    return m,points


def payload(m,points,label):
    if label is None:return None
    i,j=label;p=points[i];a,b,c=p.lines[j]
    return dict(values=dict(zip(m.names,p.x)),worst_scenario=m.ids[j],
                maximin_affine=dict(intercept=exact_text(a),x=exact_text(b),y=exact_text(c)))


def read_label(m,points,record):
    if record is None:return None
    require(isinstance(record,dict) and isinstance(record.get("values"),dict) and set(record["values"])==set(m.names)
            and all(type(x) is int for x in record["values"].values()) and record.get("worst_scenario") in m.ids,"invalid_region_winner")
    x=tuple(record["values"][k] for k in m.names)
    i=next((i for i,p in enumerate(points) if x==p.x),None)
    require(i is not None,"unrealized_region_winner")
    label=i,m.ids.index(record["worst_scenario"])
    require(canonical(payload(m,points,label))==canonical(record),"invalid_region_winner")
    return label


def counterexample(points,cell,label,meter):
    """Return a satisfiable conjunction disproving this leaf, or None.

    This is universal checking by exact halfspace feasibility, not a
    sampled optimisation or construction heuristic.
    """
    if label is None:
        for p in points:
            meter.charge()
            if possible(cell,p.requirements,meter):return p.requirements
        return None
    i,j=label;winner=points[i];active=winner.lines[j]
    for line,strict in winner.requirements:
        bad=((neg(line),not strict),)
        if possible(cell,bad,meter):return bad
    for line in winner.lines:
        bad=((sub(active,line),True),)
        if possible(cell,bad,meter):return bad
    for k,rival in enumerate(points):
        meter.charge()
        if k==i:continue
        strict=rival.rank<=winner.rank
        bad=rival.requirements+tuple((sub(line,active),strict) for line in rival.lines)
        if possible(cell,bad,meter):return bad
    return None


def session(approval,trust,cancel):
    start=time.monotonic();family=approved_family(approval,trust);limits=family["model"]["limits"]
    deadline=Deadline(start,limits["timeout_ms"],cancel);deadline.check()
    return family,limits,deadline


def verified_frontier(family,embedded,limits,deadline):
    plan=relaxed_plan(family);raw=canonical(embedded)
    checked=verify_junction(raw,plan,trusted_sha256=sha256(plan),cancel_event=Guard(deadline))
    meter=Meter(limits,deadline);meter.charge(checked["summary"]["work_records"])
    m,points=build_candidates(family,embedded["root_stages"][-1]["frontier"],meter)
    return m,points,meter,checked


def check_trees(m,points,trees,meter):
    require(isinstance(trees,list) and len(trees)==9,"invalid_region_roots")
    stats=dict(frontier_points=len(points),split_nodes=0,point_cells=0,edge_cells=0,area_cells=0,infeasible_cells=0)
    winners=set();nodes=0;cells=[]
    for root,tree in zip(roots(),trees):
        require(isinstance(tree,list) and tree,"invalid_region_tree")
        stack=[root]
        for node in tree:
            meter.charge();nodes+=1;require(nodes<=MAX_REGION_NODES,"region_node_limit")
            require(stack and isinstance(node,dict),"invalid_region_partition")
            cell=stack.pop()
            if node.get("kind")=="split":
                require(set(node)=={"kind","line"},"invalid_region_split")
                stack.extend(reversed(split(cell,parse_line(node["line"]))))
                stats["split_nodes"]+=1
            else:
                require(set(node)=={"kind","winner"} and node.get("kind")=="leaf","invalid_region_leaf")
                label=read_label(m,points,node["winner"])
                require(counterexample(points,cell,label,meter) is None,"region_leaf_counterexample")
                stats[("point_cells","edge_cells","area_cells")[dimension(cell)]]+=1
                if label is None:stats["infeasible_cells"]+=1
                else:winners.add(label[0])
                cells.append((cell,node["winner"]))
        require(not stack,"incomplete_region_partition")
    stats["distinct_winners"]=len(winners);stats["partition_nodes"]=nodes
    require(nodes==9+3*stats["split_nodes"],"region_count_invariant")
    return stats,cells


def verify_regions(raw,approval,*,trusted_sha256,cancel_event=None,_cells=False):
    family,limits,deadline=session(approval,trusted_sha256,cancel_event)
    require(type(raw) is bytes and 0<len(raw)<=limits["max_proof_bytes"],"region_proof_limit")
    try:
        cert=_json(raw)
        require(isinstance(cert,dict) and canonical(cert)==raw and set(cert)=={"schema","family_sha256","junction","trees","summary"}
                and cert["schema"]==CERTIFICATE and cert["family_sha256"]==trusted_sha256,"invalid_region_proof")
        m,points,meter,checked=verified_frontier(family,cert["junction"],limits,deadline)
        stats,cells=check_trees(m,points,cert["trees"],meter)
        stats.update(junction_work_records=checked["summary"]["work_records"],verification_work_records=meter.work,
                     assignments=checked["summary"]["assignments"])
        require(canonical(stats)==canonical(cert["summary"]),"invalid_region_summary")
        deadline.check()
        answer=dict(verified=True,certificate_sha256=sha256(raw),family_sha256=trusted_sha256,summary=stats)
        if _cells:answer["cells"]=[dict(dimension=dimension(c),vertices=vertices(c),winner=w) for c,w in cells]
        return answer
    except (CapabilityDenied,ValueError,TypeError,KeyError,IndexError,RecursionError,AttributeError):
        raise OptimizationDenied("invalid_region_proof") from None


def query_regions(raw,approval,x,y,*,trusted_sha256,cancel_event=None):
    p=(_exact(x),_exact(y));require(all(ZERO<=t<=ONE for t in p),"region_query_outside_domain")
    family,limits,deadline=session(approval,trusted_sha256,cancel_event)
    checked=verify_regions(raw,approval,trusted_sha256=trusted_sha256,cancel_event=Guard(deadline))
    cert=_json(raw);matches=[]
    for root,tree in zip(roots(),cert["trees"]):
        if not member(root,p):continue
        stack=[root]
        for node in tree:
            deadline.check();cell=stack.pop()
            if node["kind"]=="split":stack.extend(reversed(split(cell,parse_line(node["line"]))))
            elif member(cell,p):matches.append((cell,node["winner"]))
    require(len(matches)==1,"region_query_partition_invariant")
    cell,label=matches[0];m=ExactIntegerModel(family["model"])
    result=dict(verified=True,certificate_sha256=checked["certificate_sha256"],parameter=dict(x=exact_text(p[0]),y=exact_text(p[1])),
                region=dict(dimension=dimension(cell),vertices=vertices(cell)),budget=exact_text(value(budget_line(family),p)),
                status="infeasible" if label is None else "optimal",winner=None)
    if label is not None:
        qs=tuple(label["values"][k] for k in m.names)
        margins=tuple(value(policy_line(family,s,"baseline"),p)+dot(g,qs) for s,g in zip(family["model"]["scenarios"],m.gains[:-1]))
        result["winner"]=dict(values=label["values"],cost=exact_text(dot(m.costs,qs)),margins=dict(zip(m.ids,map(exact_text,margins))),
                              maximin=exact_text(min(margins)),expected_margin=exact_text(dot(m.weights,margins)),worst_scenario=label["worst_scenario"])
    deadline.check();return result


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("approval",type=Path);p.add_argument("certificate",type=Path)
    p.add_argument("--trust-sha256",required=True);p.add_argument("--at",nargs=2,metavar=("X","Y"));p.add_argument("--cells",action="store_true");a=p.parse_args()
    try:
        raw,approval=_read(a.certificate,MAX_PROOF),_read(a.approval,MAX_PLAN)
        result=(query_regions(raw,approval,*a.at,trusted_sha256=a.trust_sha256) if a.at else
                verify_regions(raw,approval,trusted_sha256=a.trust_sha256,_cells=a.cells))
        print(json.dumps(result,indent=2))
    except (OptimizationDenied,CapabilityDenied,ValueError,OSError) as exc:p.error(str(exc))


if __name__=="__main__":main()
