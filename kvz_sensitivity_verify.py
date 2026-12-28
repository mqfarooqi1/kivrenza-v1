"""Independent proof checker for affine one-parameter decision sensitivity."""
from dataclasses import dataclass
from fractions import Fraction as F
from copy import deepcopy
import argparse
from bisect import bisect_left
import json
from pathlib import Path
import re
import time

from kvz_capabilities import CapabilityDenied,_json,_read,canonical,sha256
from kvz_integer_verify import normalise,seal_integer,ExactIntegerModel,_exact,dot
from kvz_junction_verify import verify_junction,Part,MAX_PLAN,MAX_PROOF,OptimizationDenied,require,Deadline,Meter
from kvz_repair_verify import Guard

PLAN="kivrenza.sensitivity-plan/1"
CERTIFICATE="kivrenza.sensitivity-proof/1"
ZERO,ONE=F(0),F(1)
MAX_ENDPOINT_CHARS=4096
MAX_KNOTS=8192


def normalise_family(spec):
    require(isinstance(spec,dict) and set(spec)=={"model","end"},"invalid_sensitivity_family")
    model=normalise(spec["model"]);end=spec["end"]
    require(isinstance(end,dict) and set(end)=={"budget","scenarios"} and isinstance(end["scenarios"],dict)
            and set(end["scenarios"])=={s["id"] for s in model["scenarios"]},"invalid_sensitivity_endpoint")
    scenarios={}
    for k,s in sorted(end["scenarios"].items()):
        require(isinstance(s,dict) and set(s)=={"baseline","floor"},"invalid_sensitivity_endpoint")
        scenarios[k]={a:str(_exact(s[a])) for a in ("baseline","floor")}
    return dict(model=model,end=dict(budget=str(_exact(end["budget"],True)),scenarios=scenarios))


def seal_sensitivity(spec):
    raw=canonical(dict(schema=PLAN,family=normalise_family(spec)))
    require(len(raw)<=MAX_PLAN,"sensitivity_plan_limit")
    return raw


def approved_family(raw,trust):
    require(type(raw) is bytes and 0<len(raw)<=MAX_PLAN and isinstance(trust,str) and sha256(raw)==trust,"sensitivity_approval_mismatch")
    try:
        obj=_json(raw)
        require(isinstance(obj,dict) and set(obj)=={"schema","family"} and obj["schema"]==PLAN
                and seal_sensitivity(obj["family"])==raw,"invalid_sensitivity_plan")
        return obj["family"]
    except (CapabilityDenied,ValueError,TypeError,KeyError,RecursionError):
        raise OptimizationDenied("invalid_sensitivity_plan") from None


def affine(a,b):
    a,b=F(a),F(b)
    return a,b-a


def value(line,t):return line[0]+line[1]*t


def subtract(a,b):return a[0]-b[0],a[1]-b[1]


def exact_text(q):
    s=str(q);require(len(s)<=MAX_ENDPOINT_CHARS,"sensitivity_rational_limit")
    return s


def read_t(s):
    require(isinstance(s,str) and len(s)<=MAX_ENDPOINT_CHARS and re.fullmatch(r"[0-9]+(?:/[1-9][0-9]*)?",s),"invalid_sensitivity_knot")
    t=F(s);require(0<=t<=1 and str(t)==s,"invalid_sensitivity_knot")
    return t


@dataclass(frozen=True)
class Interval:
    lo:F
    hi:F
    lc:bool
    hc:bool

    def intersect(self,other):
        if other is None:return None
        lo=max(self.lo,other.lo);hi=min(self.hi,other.hi)
        lc=(self.lc if lo==self.lo else True) and (other.lc if lo==other.lo else True)
        hc=(self.hc if hi==self.hi else True) and (other.hc if hi==other.hi else True)
        return Interval(lo,hi,lc,hc) if lo<hi or lo==hi and lc and hc else None

    def clip(self,line,strict=False):
        """Intersect with a + b*t >= 0, or > 0 for a strict inequality."""
        a,b=line
        if not b:return self if a>0 or a==0 and not strict else None
        root=-a/b
        if b>0:
            if root>self.hi:return None
            return self.intersect(Interval(root,self.hi,not strict,self.hc))
        if root<self.lo:return None
        return self.intersect(Interval(self.lo,root,self.lc,not strict))

    def contains(self,t):
        return (self.lo<t or self.lo==t and self.lc) and (t<self.hi or t==self.hi and self.hc)


UNIT=Interval(ZERO,ONE,True,True)


@dataclass(frozen=True)
class Candidate:
    x:tuple
    lines:tuple
    rank:tuple
    feasible:object


def relaxed_plan(family):
    """Use maximum endpoint budget and fixed resource rows; policy is irrelevant to the frontier."""
    obj=deepcopy(family["model"])
    obj["budget"]=str(max(F(obj["budget"]),F(family["end"]["budget"])))
    for s in obj["scenarios"]:
        s.update(baseline="0",floor="0",require_positive=False)
    return seal_integer(obj)


def build_candidates(family,frontier,meter):
    m=ExactIntegerModel(family["model"]);end=family["end"]
    budget=affine(family["model"]["budget"],end["budget"])
    scenarios=family["model"]["scenarios"]
    base=[affine(s["baseline"],end["scenarios"][s["id"]]["baseline"]) for s in scenarios]
    floors=[affine(s["floor"],end["scenarios"][s["id"]]["floor"]) for s in scenarios]
    part=Part(m,tuple(range(len(m.names))),[])
    points=[]
    for x in frontier:
        meter.charge()
        p=part.point(tuple(x));lines=tuple((a+e,b) for (a,b),e in zip(base,p.effects))
        interval=UNIT.clip((budget[0]-p.cost,budget[1]))
        for line,floor,positive in zip(lines,floors,m.positive):
            if interval is None:break
            meter.charge();interval=interval.clip(subtract(line,floor))
            if positive and interval is not None:
                meter.charge();interval=interval.clip(line,True)
        points.append(Candidate(p.x,lines,(p.expected,-p.cost,tuple(-v for v in p.x)),interval))
    return m,points


def label_at(candidate,t):
    if candidate.feasible is None or not candidate.feasible.contains(t):return None
    return min(range(len(candidate.lines)),key=lambda j:(value(candidate.lines[j],t),j))


def payload(m,points,label):
    if label is None:return None
    i,j=label;p=points[i];a,b=p.lines[j]
    return dict(values=dict(zip(m.names,p.x)),worst_scenario=m.ids[j],maximin_affine=dict(intercept=exact_text(a),slope=exact_text(b)))


def read_label(m,points,record):
    if record is None:return None
    require(isinstance(record,dict) and isinstance(record.get("values"),dict) and set(record["values"])==set(m.names)
            and all(type(x) is int for x in record["values"].values()) and record.get("worst_scenario") in m.ids,"invalid_sensitivity_winner")
    x=tuple(record["values"][k] for k in m.names)
    i=next((i for i,p in enumerate(points) if p.x==x),None)
    require(i is not None,"unrealized_sensitivity_winner")
    label=i,m.ids.index(record["worst_scenario"])
    require(canonical(record)==canonical(payload(m,points,label)),"invalid_sensitivity_winner")
    return label


def check_cell(m,points,cell,record,meter):
    """No samples: prove every t in cell by exact linear inequality intersections."""
    label=read_label(m,points,record)
    if label is None:
        for p in points:
            meter.charge()
            require(cell.intersect(p.feasible) is None,"false_sensitivity_infeasible")
        return
    i,j=label;winner=points[i];active=winner.lines[j]
    require(cell.intersect(winner.feasible)==cell,"sensitivity_winner_infeasible")
    for line in winner.lines:
        meter.charge()
        require(cell.clip(subtract(active,line),True) is None,"invalid_sensitivity_active_scenario")
    for k,rival in enumerate(points):
        meter.charge()
        if k==i:continue
        possible=cell.intersect(rival.feasible)
        # Secondary expectation differences are constant because weights/effects
        # are fixed and the varying baselines are shared by all candidates.
        # A superior secondary rank wins when its minimum is >= the incumbent;
        # otherwise it must make every scenario strictly better.
        strict=rival.rank<=winner.rank
        for line in rival.lines:
            if possible is None:break
            meter.charge();possible=possible.clip(subtract(line,active),strict)
        require(possible is None,"sensitivity_better_decision_exists")


def check_knots(m,points,knots,meter):
    require(isinstance(knots,list) and 2<=len(knots)<=MAX_KNOTS,"sensitivity_knot_limit")
    ts=[]
    for knot in knots:
        meter.charge()
        require(isinstance(knot,dict) and set(knot)=={"at","point","open_after"},"invalid_sensitivity_knot")
        t=read_t(knot["at"]);require(not ts or ts[-1]<t,"invalid_sensitivity_knot_order");ts.append(t)
    require(ts[0]==ZERO and ts[-1]==ONE and knots[-1]["open_after"] is None,"incomplete_sensitivity_coverage")
    for i,(t,knot) in enumerate(zip(ts,knots)):
        check_cell(m,points,Interval(t,t,True,True),knot["point"],meter)
        if i+1<len(ts):check_cell(m,points,Interval(t,ts[i+1],False,False),knot["open_after"],meter)
    return dict(frontier_points=len(points),knots=len(ts),point_cells=len(ts),open_cells=len(ts)-1,
                infeasible_cells=sum(k["point"] is None for k in knots)+sum(k["open_after"] is None for k in knots[:-1]),
                distinct_winners=len({tuple(k[a]["values"][v] for v in m.names) for i,k in enumerate(knots)
                                      for a in ("point","open_after") if k[a] is not None}))


def session(approval,trust,cancel):
    start=time.monotonic();family=approved_family(approval,trust);limits=family["model"]["limits"]
    deadline=Deadline(start,limits["timeout_ms"],cancel);deadline.check()
    return family,limits,deadline


def verified_frontier(family,embedded,limits,deadline):
    plan=relaxed_plan(family)
    raw=canonical(embedded)
    checked=verify_junction(raw,plan,trusted_sha256=sha256(plan),cancel_event=Guard(deadline))
    meter=Meter(limits,deadline);meter.charge(checked["summary"]["work_records"])
    m,points=build_candidates(family,embedded["root_stages"][-1]["frontier"],meter)
    return m,points,meter,checked


def verify_sensitivity(raw,approval,*,trusted_sha256,cancel_event=None):
    family,limits,deadline=session(approval,trusted_sha256,cancel_event)
    require(type(raw) is bytes and 0<len(raw)<=limits["max_proof_bytes"],"sensitivity_proof_limit")
    try:
        cert=_json(raw)
        require(isinstance(cert,dict) and canonical(cert)==raw and set(cert)=={"schema","family_sha256","junction","knots","summary"}
                and cert["schema"]==CERTIFICATE and cert["family_sha256"]==trusted_sha256,"invalid_sensitivity_proof")
        m,points,meter,checked=verified_frontier(family,cert["junction"],limits,deadline)
        stats=check_knots(m,points,cert["knots"],meter)
        stats.update(junction_work_records=checked["summary"]["work_records"],verification_work_records=meter.work,
                     assignments=checked["summary"]["assignments"])
        require(canonical(stats)==canonical(cert["summary"]),"invalid_sensitivity_summary")
        deadline.check()
        return dict(verified=True,certificate_sha256=sha256(raw),family_sha256=trusted_sha256,
                    summary=stats,knots=cert["knots"])
    except (CapabilityDenied,ValueError,TypeError,KeyError,IndexError,RecursionError,AttributeError):
        raise OptimizationDenied("invalid_sensitivity_proof") from None


def query_sensitivity(raw,approval,t,*,trusted_sha256,cancel_event=None):
    """Verify then evaluate the exact certified decision at an arbitrary rational t."""
    t=_exact(t);require(ZERO<=t<=ONE,"sensitivity_parameter_outside_domain")
    family,limits,deadline=session(approval,trusted_sha256,cancel_event)
    checked=verify_sensitivity(raw,approval,trusted_sha256=trusted_sha256,cancel_event=Guard(deadline))
    knots=checked["knots"];ts=[read_t(k["at"]) for k in knots];i=bisect_left(ts,t)
    point=i<len(ts) and ts[i]==t
    label=knots[i]["point"] if point else knots[i-1]["open_after"]
    region=dict(kind="point",at=exact_text(t)) if point else dict(kind="open",lower=exact_text(ts[i-1]),upper=exact_text(ts[i]))
    m=ExactIntegerModel(family["model"]);end=family["end"]
    budget=value(affine(family["model"]["budget"],end["budget"]),t)
    result=dict(verified=True,certificate_sha256=checked["certificate_sha256"],t=exact_text(t),region=region,
                budget=exact_text(budget),status="infeasible" if label is None else "optimal",winner=None)
    if label is not None:
        x=tuple(label["values"][k] for k in m.names)
        margins=tuple(value(affine(s["baseline"],end["scenarios"][s["id"]]["baseline"]),t)+dot(g,x)
                      for s,g in zip(family["model"]["scenarios"],m.gains[:-1]))
        result["winner"]=dict(values=label["values"],cost=exact_text(dot(m.costs,x)),
                              margins=dict(zip(m.ids,map(exact_text,margins))),maximin=exact_text(min(margins)),
                              expected_margin=exact_text(dot(m.weights,margins)),worst_scenario=label["worst_scenario"])
    deadline.check()
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("approval",type=Path);p.add_argument("certificate",type=Path)
    p.add_argument("--trust-sha256",required=True);p.add_argument("--at",help="query an exact rational parameter in [0,1]");a=p.parse_args()
    try:
        raw,approval=_read(a.certificate,MAX_PROOF),_read(a.approval,MAX_PLAN)
        result=(verify_sensitivity(raw,approval,trusted_sha256=a.trust_sha256) if a.at is None else
                query_sensitivity(raw,approval,a.at,trusted_sha256=a.trust_sha256))
        print(json.dumps(result,indent=2))
    except (OptimizationDenied,CapabilityDenied,ValueError,OSError) as exc:p.error(str(exc))


if __name__=="__main__":main()
