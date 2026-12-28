"""Construct an exact continuous sensitivity envelope by frontier tournaments."""
from bisect import bisect_left
from dataclasses import dataclass
import argparse
import json
from pathlib import Path

from kvz_capabilities import CapabilityDenied,_json,_read,canonical,sha256
from kvz_junction import solve_junction
from kvz_sensitivity_verify import (ZERO,ONE,MAX_KNOTS,MAX_PLAN,MAX_PROOF,CERTIFICATE,OptimizationDenied,
    require,Guard,Meter,session,relaxed_plan,verified_frontier,seal_sensitivity,
    label_at,value,subtract,payload,exact_text,check_knots)


@dataclass
class Envelope:
    ts:list
    points:list
    opens:list

    def lookup(self,t):
        i=bisect_left(self.ts,t)
        if i<len(self.ts) and self.ts[i]==t:return self.points[i]
        return self.opens[i-1]


def crossing(a,b,lo,hi):
    c,d=subtract(a,b)
    if d:
        t=-c/d
        if lo<t<hi:return t
    return None


def sample(ts,fn,meter):
    require(len(ts)<=MAX_KNOTS,"sensitivity_knot_limit")
    points=[];opens=[]
    for i,t in enumerate(ts):
        meter.charge();points.append(fn(t))
        if i+1<len(ts):
            meter.charge();opens.append(fn((t+ts[i+1])/2))
    return Envelope(ts,points,opens)


def compact(e):
    # Drop interior knots only when both adjoining open cells and the
    # singleton cell carry exactly the same winner and active scenario.
    keep=[0]+[i for i in range(1,len(e.ts)-1) if not e.opens[i-1]==e.points[i]==e.opens[i]]+[len(e.ts)-1]
    return Envelope([e.ts[i] for i in keep],[e.points[i] for i in keep],[e.opens[i] for i in keep[:-1]])


def single(i,p,meter):
    if p.feasible is None:return Envelope([ZERO,ONE],[None,None],[None])
    ts={ZERO,ONE,p.feasible.lo,p.feasible.hi}
    for j,a in enumerate(p.lines):
        for b in p.lines[:j]:
            meter.charge();t=crossing(a,b,p.feasible.lo,p.feasible.hi)
            if t is not None:ts.add(t)
    def choose(t):
        j=label_at(p,t)
        return None if j is None else (i,j)
    return compact(sample(sorted(ts),choose,meter))


def merge(a,b,points,meter):
    ts=sorted(set(a.ts)|set(b.ts));extra=set()
    require(len(ts)<=MAX_KNOTS,"sensitivity_knot_limit")
    for lo,hi in zip(ts,ts[1:]):
        meter.charge();mid=(lo+hi)/2
        left,right=a.lookup(mid),b.lookup(mid)
        if left is not None and right is not None:
            i,j=left;k,l=right
            t=crossing(points[i].lines[j],points[k].lines[l],lo,hi)
            if t is not None:extra.add(t)
    def choose(t):
        left,right=a.lookup(t),b.lookup(t)
        if left is None:return right
        if right is None:return left
        i,j=left;k,l=right
        return left if (value(points[i].lines[j],t),points[i].rank)>(value(points[k].lines[l],t),points[k].rank) else right
    return compact(sample(sorted(set(ts)|extra),choose,meter))


def envelope(points,meter):
    level=[single(i,p,meter) for i,p in enumerate(points)]
    if not level:return Envelope([ZERO,ONE],[None,None],[None])
    while len(level)>1:
        level=[merge(level[i],level[i+1],points,meter) if i+1<len(level) else level[i] for i in range(0,len(level),2)]
    return level[0]


def solve_sensitivity(approval,*,trusted_sha256,cancel_event=None):
    family,limits,deadline=session(approval,trusted_sha256,cancel_event)
    plan=relaxed_plan(family)
    junction=json.loads(solve_junction(plan,trusted_sha256=sha256(plan),cancel_event=Guard(deadline)))
    m,points,meter,checked=verified_frontier(family,junction,limits,deadline)
    search=Meter(limits,deadline);search.charge(meter.work)
    e=envelope(points,search)
    knots=[dict(at=exact_text(t),point=payload(m,points,e.points[i]),
                open_after=payload(m,points,e.opens[i]) if i<len(e.opens) else None) for i,t in enumerate(e.ts)]
    stats=check_knots(m,points,knots,meter)
    stats.update(junction_work_records=checked["summary"]["work_records"],verification_work_records=meter.work,
                 assignments=checked["summary"]["assignments"])
    raw=canonical(dict(schema=CERTIFICATE,family_sha256=trusted_sha256,junction=junction,knots=knots,summary=stats))
    require(len(raw)<=limits["max_proof_bytes"],"sensitivity_proof_limit")
    deadline.check()
    return raw


def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest="command",required=True)
    seal=sub.add_parser("seal");seal.add_argument("family",type=Path);seal.add_argument("--out",type=Path,required=True)
    solve=sub.add_parser("solve");solve.add_argument("approval",type=Path);solve.add_argument("--trust-sha256",required=True)
    solve.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    try:
        if a.command=="seal":
            raw=seal_sensitivity(_json(_read(a.family,MAX_PLAN)));result=dict(family_sha256=sha256(raw))
        else:
            approval=_read(a.approval,MAX_PLAN);raw=solve_sensitivity(approval,trusted_sha256=a.trust_sha256)
            cert=json.loads(raw);result=dict(certificate_sha256=sha256(raw),summary=cert["summary"],knots=cert["knots"])
        with a.out.open("xb") as f:f.write(raw)
        print(json.dumps(result,indent=2))
    except (OptimizationDenied,CapabilityDenied,ValueError,OSError) as exc:p.error(str(exc))


if __name__=="__main__":main()
