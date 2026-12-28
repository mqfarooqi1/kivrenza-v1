"""Construct certified two-dimensional decision maps by adaptive refinement."""
import argparse
import json
from pathlib import Path

from kvz_capabilities import CapabilityDenied,_json,_read,canonical,sha256
from kvz_junction import solve_junction
from kvz_regions_verify import (MAX_REGION_NODES,MAX_PLAN,MAX_PROOF,CERTIFICATE,OptimizationDenied,require,Guard,Meter,
    session,relaxed_plan,verified_frontier,seal_regions,payload,counterexample,check_trees)
from kvz_region_geometry import roots,center,value,satisfied,crosses,primitive,line_text,split


def choose(points,p,meter):
    best=None;label=None
    for i,c in enumerate(points):
        meter.charge()
        if not all(satisfied(q,p) for q in c.requirements):continue
        j=min(range(len(c.lines)),key=lambda k:(value(c.lines[k],p),k))
        score=(value(c.lines[j],p),c.rank)
        if best is None or score>best:best=score;label=i,j
    return label


def construct(m,points,meter):
    trees=[];nodes=0
    for root in roots():
        stack=[root];tree=[]
        while stack:
            cell=stack.pop();nodes+=1;meter.charge()
            require(nodes<=MAX_REGION_NODES,"region_node_limit")
            p=center(cell);label=choose(points,p,meter)
            bad=counterexample(points,cell,label,meter)
            if bad is None:node=dict(kind="leaf",winner=payload(m,points,label))
            else:
                # A violating conjunction has a feasible witness but cannot
                # hold at the sample's correct winner. At least one false
                # condition must cross the relative interior.
                line=next((primitive(q[0]) for q in bad if not satisfied(q,p) and crosses(cell,q[0])),None)
                require(line is not None,"region_refinement_invariant")
                node=dict(kind="split",line=line_text(line))
                stack.extend(reversed(split(cell,line)))
            meter.record(node);tree.append(node)
        trees.append(tree)
    return trees


def solve_regions(approval,*,trusted_sha256,cancel_event=None):
    family,limits,deadline=session(approval,trusted_sha256,cancel_event)
    plan=relaxed_plan(family)
    junction=json.loads(solve_junction(plan,trusted_sha256=sha256(plan),cancel_event=Guard(deadline)))
    m,points,meter,checked=verified_frontier(family,junction,limits,deadline)
    search=Meter(limits,deadline);search.charge(meter.work)
    trees=construct(m,points,search)
    stats,_=check_trees(m,points,trees,meter)
    stats.update(junction_work_records=checked["summary"]["work_records"],verification_work_records=meter.work,
                 assignments=checked["summary"]["assignments"])
    raw=canonical(dict(schema=CERTIFICATE,family_sha256=trusted_sha256,junction=junction,trees=trees,summary=stats))
    require(len(raw)<=limits["max_proof_bytes"],"region_proof_limit")
    deadline.check();return raw


def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest="command",required=True)
    seal=sub.add_parser("seal");seal.add_argument("family",type=Path);seal.add_argument("--out",type=Path,required=True)
    solve=sub.add_parser("solve");solve.add_argument("approval",type=Path);solve.add_argument("--trust-sha256",required=True);solve.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    try:
        if a.command=="seal":
            raw=seal_regions(_json(_read(a.family,MAX_PLAN)));result=dict(family_sha256=sha256(raw))
        else:
            approval=_read(a.approval,MAX_PLAN);raw=solve_regions(approval,trusted_sha256=a.trust_sha256)
            result=dict(certificate_sha256=sha256(raw),summary=json.loads(raw)["summary"])
        with a.out.open("xb") as f:f.write(raw)
        print(json.dumps(result,indent=2))
    except (OptimizationDenied,CapabilityDenied,ValueError,OSError) as exc:p.error(str(exc))


if __name__=="__main__":main()
