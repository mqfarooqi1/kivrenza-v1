"""Standalone checker for exact robust binary optimization proof partitions."""
from dataclasses import dataclass
from fractions import Fraction
import json
import re
import time

from kvz_capabilities import CapabilityDenied,_json,canonical,sha256

PLAN="kivrenza.binary-optimization-plan/1"
CERTIFICATE="kivrenza.binary-optimization-proof/1"
MAX_ITEMS=48
MAX_SCENARIOS=16
MAX_PLAN=256*1024
MAX_PROOF=8*1024*1024
MAX_NODES=200000
_ID=re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,63}")
_NUM=re.compile(r"[+-]?[0-9]+(?:/[1-9][0-9]*|\.[0-9]+)?")


class OptimizationDenied(Exception):
    def __init__(self,code):
        self.code=code
        super().__init__(code)


def require(ok,code):
    if not ok:raise OptimizationDenied(code)


def _id(v):return isinstance(v,str) and _ID.fullmatch(v) is not None


def _number(v,nonnegative=False):
    require(isinstance(v,str) and len(v)<=128 and _NUM.fullmatch(v) is not None,"invalid_exact_number")
    q=Fraction(v)
    require(not nonnegative or q>=0,"negative_cost_or_weight")
    return q


class Deadline:
    def __init__(self,start,timeout,cancel):
        self.end=start+timeout/1000
        self.cancel=cancel
    def check(self):
        if self.cancel is not None and self.cancel.is_set():raise OptimizationDenied("cancelled")
        if time.monotonic()>=self.end:raise OptimizationDenied("optimization_deadline")


def _normalise(spec):
    require(isinstance(spec,dict) and set(spec)=={"items","scenarios","budget","limits"},"invalid_optimization_model")
    scenario=spec["scenarios"];items=spec["items"]
    require(isinstance(scenario,list) and 1<=len(scenario)<=MAX_SCENARIOS,"scenario_limit")
    require(isinstance(items,list) and 1<=len(items)<=MAX_ITEMS,"item_limit")
    scenarios=[];seen=set()
    for s in scenario:
        require(isinstance(s,dict) and set(s)=={"id","baseline","weight","floor","require_positive"}
                and _id(s["id"]) and s["id"] not in seen and type(s["require_positive"]) is bool,
                "invalid_scenario")
        seen.add(s["id"])
        scenarios.append(dict(id=s["id"],baseline=str(_number(s["baseline"])),
                    weight=str(_number(s["weight"],True)),floor=str(_number(s["floor"])),
                    require_positive=s["require_positive"]))
    require(sum((Fraction(s["weight"]) for s in scenarios),Fraction(0))==1,"scenario_weights_must_sum_to_one")
    scenarios.sort(key=lambda s:s["id"])
    normal=[];names=set()
    for item in items:
        require(isinstance(item,dict) and set(item)=={"id","cost","effects"}
                and _id(item["id"]) and item["id"] not in names,"invalid_item")
        effects=item["effects"]
        require(isinstance(effects,dict) and effects.keys()==seen,"invalid_item_effects")
        names.add(item["id"])
        normal.append(dict(id=item["id"],cost=str(_number(item["cost"],True)),
                           effects={k:str(_number(v)) for k,v in sorted(effects.items())}))
    limits=spec["limits"]
    require(isinstance(limits,dict) and set(limits)=={"timeout_ms","max_nodes","max_proof_bytes"}
            and type(limits["timeout_ms"]) is int and 1<=limits["timeout_ms"]<=600000
            and type(limits["max_nodes"]) is int and 1<=limits["max_nodes"]<=MAX_NODES
            and type(limits["max_proof_bytes"]) is int and 1<=limits["max_proof_bytes"]<=MAX_PROOF,
            "invalid_optimization_limits")
    return dict(items=sorted(normal,key=lambda x:x["id"]),scenarios=scenarios,
                budget=str(_number(spec["budget"],True)),limits=limits)


def seal_optimization(spec):
    raw=canonical(dict(schema=PLAN,model=_normalise(spec)))
    require(len(raw)<=MAX_PLAN,"optimization_plan_limit")
    return raw


def approved_model(approval,trusted_sha256):
    require(type(approval) is bytes and 0<len(approval)<=MAX_PLAN,"optimization_plan_limit")
    require(isinstance(trusted_sha256,str) and sha256(approval)==trusted_sha256,"optimization_approval_mismatch")
    try:
        obj=_json(approval)
        require(isinstance(obj,dict) and set(obj)=={"schema","model"} and obj["schema"]==PLAN,
                "invalid_optimization_plan")
        require(seal_optimization(obj["model"])==approval,"optimization_plan_mismatch")
        return obj["model"]
    except (CapabilityDenied,ValueError,TypeError,RecursionError):
        raise OptimizationDenied("invalid_optimization_plan") from None


@dataclass(frozen=True)
class State:
    cost: Fraction
    margins: tuple
    mask: int
    depth: int


class ExactModel:
    """Approved rational coefficients and shared, independently checkable bounds."""
    def __init__(self,obj):
        self.obj=obj
        self.names=tuple(i["id"] for i in obj["items"])
        self.ids=tuple(s["id"] for s in obj["scenarios"])
        self.n=len(self.names);self.s=len(self.ids)
        self.costs=tuple(Fraction(i["cost"]) for i in obj["items"])
        self.effects=tuple(tuple(Fraction(i["effects"][k]) for k in self.ids) for i in obj["items"])
        self.weights=tuple(Fraction(s["weight"]) for s in obj["scenarios"])
        self.floors=tuple(Fraction(s["floor"]) for s in obj["scenarios"])
        self.positive=tuple(s["require_positive"] for s in obj["scenarios"])
        self.budget=Fraction(obj["budget"])
        self.baselines=tuple(Fraction(s["baseline"]) for s in obj["scenarios"])
        self.expected_effects=tuple(sum((x*w for x,w in zip(row,self.weights)),Fraction(0)) for row in self.effects)
        # Sorted by exact gain/cost. Free positive items always come first.
        gains=[tuple(row[j] for row in self.effects) for j in range(self.s)]+[self.expected_effects]
        self.orders=tuple(tuple(sorted((i for i,g in enumerate(gs) if g>0),
                     key=lambda i:(self.costs[i]!=0,
                      -(gs[i]/self.costs[i]) if self.costs[i]!=0 else Fraction(0),i))) for gs in gains)
        self.gains=gains

    def initial(self):return State(Fraction(0),self.baselines,0,0)

    def step(self,state,on):
        i=state.depth
        require(i<self.n,"invalid_prefix")
        if on:
            return State(state.cost+self.costs[i],
                         tuple(x+y for x,y in zip(state.margins,self.effects[i])),
                         state.mask|(1<<i),i+1)
        return State(state.cost,state.margins,state.mask,i+1)

    def prefix(self,path):
        state=self.initial()
        for bit in path:state=self.step(state,bit=="1")
        return state

    def expected(self,margins):
        return sum((v*w for v,w in zip(margins,self.weights)),Fraction(0))

    def _extra(self,state,j):
        remaining=self.budget-state.cost
        extra=Fraction(0)
        for i in self.orders[j]:
            if i<state.depth:continue
            cost=self.costs[i];gain=self.gains[j][i]
            if cost==0:extra+=gain
            elif remaining>=cost:extra+=gain;remaining-=cost
            else:
                extra+=remaining*gain/cost
                break
        return extra

    def bounds(self,state):
        require(state.cost<=self.budget,"budget_exceeded")
        upper=tuple(v+self._extra(state,j) for j,v in enumerate(state.margins))
        expected=self.expected(state.margins)+self._extra(state,self.s)
        score=(min(upper),expected,-state.cost,-state.mask)
        payload=dict(scenario_upper={k:str(v) for k,v in zip(self.ids,upper)},
                     maximin_upper=str(min(upper)),expected_upper=str(expected),
                     cost_lower=str(state.cost),mask_lower=state.mask)
        return upper,score,payload

    def floor_failure(self,upper):
        for j,v in enumerate(upper):
            if v<self.floors[j] or self.positive[j] and v<=0:return j
        return None

    def feasible(self,state):
        return state.cost<=self.budget and self.floor_failure(state.margins) is None

    def score(self,state):
        return (min(state.margins),self.expected(state.margins),-state.cost,-state.mask)

    def witness(self,state):
        return dict(mask=state.mask,selected=[name for i,name in enumerate(self.names) if state.mask&(1<<i)],
                   cost=str(state.cost),margins={k:str(v) for k,v in zip(self.ids,state.margins)},
                   maximin=str(min(state.margins)),expected_margin=str(self.expected(state.margins)))

    def from_mask(self,mask):
        require(type(mask) is int and 0<=mask<(1<<self.n),"invalid_winner_mask")
        return self.prefix("".join("1" if mask&(1<<i) else "0" for i in range(self.n)))


def proof_summary(proof,n):
    counts={k:0 for k in ("budget","floor","objective","leaf")}
    coverage={k:0 for k in counts}
    for node in proof:
        reason=node["reason"]
        counts[reason]+=1
        coverage[reason]+=1<<(n-len(node["prefix"]))
    return dict(assignments=1<<n,terminal_nodes=len(proof),tree_nodes=2*len(proof)-1,
                counts=counts,covered_assignments=coverage,explicit_leaves=counts["leaf"],
                pruned_assignments=(1<<n)-coverage["leaf"])


def verify_optimization(certificate,approval,*,trusted_sha256,cancel_event=None):
    """Check a complete disjoint prefix cover and exact bounds, not a solver replay."""
    start=time.monotonic()
    obj=approved_model(approval,trusted_sha256)
    deadline=Deadline(start,obj["limits"]["timeout_ms"],cancel_event)
    require(type(certificate) is bytes and 0<len(certificate)<=obj["limits"]["max_proof_bytes"],
            "optimization_proof_limit")
    deadline.check()
    try:cert=_json(certificate)
    except CapabilityDenied:raise OptimizationDenied("invalid_optimization_proof") from None
    require(isinstance(cert,dict) and set(cert)=={"schema","model_sha256","status","winner","proof","summary"}
            and cert["schema"]==CERTIFICATE and cert["model_sha256"]==trusted_sha256
            and canonical(cert)==certificate,"invalid_optimization_proof")
    model=ExactModel(obj);winner=cert["winner"]
    if winner is None:
        require(cert["status"]=="infeasible","invalid_winner")
        incumbent=None
    else:
        require(isinstance(winner,dict) and cert["status"]=="optimal" and "mask" in winner,"invalid_winner")
        incumbent=model.from_mask(winner["mask"])
        require(model.feasible(incumbent) and canonical(model.witness(incumbent))==canonical(winner),
                "invalid_winner")
    proof=cert["proof"]
    require(isinstance(proof,list) and proof and 2*len(proof)-1<=obj["limits"]["max_nodes"],
            "optimization_node_limit")
    cursor=0
    for node in proof:
        deadline.check()
        require(isinstance(node,dict) and "prefix" in node and "reason" in node,"invalid_proof_node")
        path=node["prefix"];reason=node["reason"]
        require(isinstance(path,str) and len(path)<=model.n and all(c in "01" for c in path),
                "invalid_prefix")
        interval_size=1<<(model.n-len(path))
        left=(int(path,2) if path else 0)*interval_size
        require(left==cursor,"proof_partition_mismatch")
        cursor+=interval_size
        state=model.prefix(path)
        if reason=="budget":
            require(set(node)=={"prefix","reason"} and state.cost>model.budget,"invalid_budget_bound")
        elif reason=="floor":
            require(set(node)=={"prefix","reason","scenario","upper"} and state.cost<=model.budget,
                    "invalid_floor_bound")
            upper,_,_=model.bounds(state);j=model.floor_failure(upper)
            require(j is not None and node["scenario"]==model.ids[j] and node["upper"]==str(upper[j]),
                    "invalid_floor_bound")
        elif reason=="objective":
            require(set(node)=={"prefix","reason","bound"} and incumbent is not None
                    and state.cost<=model.budget,"invalid_objective_bound")
            _,score,payload=model.bounds(state)
            require(score<=model.score(incumbent) and canonical(node["bound"])==canonical(payload),
                    "invalid_objective_bound")
        elif reason=="leaf":
            require(set(node)=={"prefix","reason"} and state.depth==model.n,"invalid_leaf")
            require(not model.feasible(state) or incumbent is not None and model.score(state)<=model.score(incumbent),
                    "leaf_beats_winner")
        else:raise OptimizationDenied("invalid_proof_reason")
    require(cursor==1<<model.n,"proof_partition_mismatch")
    summary=proof_summary(proof,model.n)
    require(canonical(summary)==canonical(cert["summary"]),"invalid_proof_summary")
    deadline.check()
    return dict(verified=True,certificate_sha256=sha256(certificate),status=cert["status"],
                selected_mask=None if incumbent is None else incumbent.mask,summary=summary)


def main():
    """Independent command line checker; never imports the search engine."""
    import argparse
    from pathlib import Path
    from kvz_capabilities import _read
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("approval",type=Path)
    ap.add_argument("certificate",type=Path)
    ap.add_argument("--trust-sha256",required=True)
    args=ap.parse_args()
    try:
        result=verify_optimization(_read(args.certificate,MAX_PROOF),_read(args.approval,MAX_PLAN),
                                  trusted_sha256=args.trust_sha256)
        print(json.dumps(result,indent=2))
    except (OptimizationDenied,CapabilityDenied,ValueError,OSError) as exc:
        ap.error(str(exc))


if __name__=="__main__":main()
