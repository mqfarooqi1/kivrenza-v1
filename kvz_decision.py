"""Certified robust decision synthesis over exact factorial workflow experiments."""
import argparse
from fractions import Fraction
import itertools
import json
from pathlib import Path
import re
import time

from kvz_capabilities import CapabilityDenied,_bindings,_json,_read,canonical,sha256
from kvz_workflow import _Deadline,_Stop,MAX_PLAN,_id
from kvz_counterfactual import (Endpoint,ExperimentDenied,PLAN as EXPERIMENT_PLAN,
    MAX_APPROVAL,MAX_CERTIFICATE as MAX_EXPERIMENT_CERTIFICATE,verify_experiment)

PLAN="kivrenza.robust-decision-plan/1"
CERTIFICATE="kivrenza.robust-decision-certificate/1"
MAX_POLICY=128*1024
MAX_CERTIFICATE=8*1024*1024
METRICS=("maximin","minimax_regret","expected_margin","min_cost")
_NUMBER=re.compile(r"[+-]?[0-9]+(?:/[1-9][0-9]*|\.[0-9]+)?")


class DecisionDenied(Exception):
    def __init__(self,code,scenario=None,stage=None):
        self.code,self.scenario,self.stage=code,scenario,stage
        super().__init__(code)


def require(ok,code):
    if not ok:raise DecisionDenied(code)


def _number(value,nonnegative=False):
    require(isinstance(value,str) and len(value)<=128 and _NUMBER.fullmatch(value) is not None,
            "invalid_exact_number")
    result=Fraction(value)
    require(not nonnegative or result>=0,"negative_cost_or_weight")
    return result


def _experiment_factors(approval):
    require(type(approval) is bytes and 0<len(approval)<=MAX_APPROVAL,"experiment_plan_limit")
    try:
        obj=_json(approval)
        require(isinstance(obj,dict) and obj.get("schema")==EXPERIMENT_PLAN and canonical(obj)==approval,
                "invalid_experiment_plan")
        factors=obj["spec"]["factors"]
        require(isinstance(factors,list) and 2<=len(factors)<=4,"decision_factor_limit")
        ids=[f["id"] for f in factors]
        require(all(_id(i) for i in ids) and ids==sorted(set(ids)),"invalid_experiment_factors")
        return ids
    except (CapabilityDenied,KeyError,TypeError,ValueError,RecursionError):
        raise DecisionDenied("invalid_experiment_plan") from None


def _masks(ids,selected):
    bits=[1<<i for i,name in enumerate(ids) if name in selected]
    return sorted(sum(v for v,enabled in zip(bits,flags) if enabled)
                  for flags in itertools.product((False,True),repeat=len(bits)))


def _names(ids,mask):
    return [name for i,name in enumerate(ids) if mask&(1<<i)]


def _normalise(approval,spec):
    ids=_experiment_factors(approval);all_ids=set(ids)
    require(isinstance(spec,dict) and set(spec)=={"decisions","uncertainties","costs","weights",
                                "constraints","objectives","limits"},"invalid_decision_spec")
    decisions,uncertainties=spec["decisions"],spec["uncertainties"]
    require(isinstance(decisions,list) and isinstance(uncertainties,list)
            and decisions and uncertainties and len(decisions)+len(uncertainties)==len(ids)
            and all(isinstance(x,str) for x in decisions+uncertainties),"invalid_factor_partition")
    d,u=set(decisions),set(uncertainties)
    require(len(d)==len(decisions) and len(u)==len(uncertainties) and not d&u and d|u==all_ids,
            "invalid_factor_partition")
    costs=spec["costs"]
    require(isinstance(costs,dict) and set(costs)==d,"invalid_decision_costs")
    costs={k:str(_number(v,True)) for k,v in sorted(costs.items())}
    masks=_masks(ids,u)
    weights=spec["weights"]
    require(isinstance(weights,list) and len(weights)==len(masks),"invalid_uncertainty_weights")
    weight_by_mask={}
    for row in weights:
        require(isinstance(row,dict) and set(row)=={"enabled","weight"}
                and isinstance(row["enabled"],list) and len(row["enabled"])<=len(u)
                and all(isinstance(x,str) for x in row["enabled"]),"invalid_uncertainty_weights")
        names=set(row["enabled"])
        require(len(names)==len(row["enabled"]) and names<=u,"invalid_uncertainty_weights")
        mask=sum(1<<i for i,name in enumerate(ids) if name in names)
        require(mask not in weight_by_mask,"duplicate_uncertainty_state")
        weight_by_mask[mask]=_number(row["weight"],True)
    require(set(weight_by_mask)==set(masks) and sum(weight_by_mask.values(),Fraction(0))==1,
            "uncertainty_weights_must_sum_to_one")
    constraints=spec["constraints"]
    require(isinstance(constraints,dict) and set(constraints)=={"max_cost","min_margin","require_holds"}
            and type(constraints["require_holds"]) is bool,"invalid_decision_constraints")
    c=dict(max_cost=str(_number(constraints["max_cost"],True)),
           min_margin=str(_number(constraints["min_margin"])),require_holds=constraints["require_holds"])
    objectives=spec["objectives"]
    require(isinstance(objectives,list) and 1<=len(objectives)<=len(METRICS)
            and all(isinstance(x,str) and x in METRICS for x in objectives)
            and len(set(objectives))==len(objectives),"invalid_objectives")
    limits=spec["limits"]
    require(isinstance(limits,dict) and set(limits)=={"timeout_ms","max_certificate_bytes"}
            and type(limits["timeout_ms"]) is int and 1<=limits["timeout_ms"]<=600000
            and type(limits["max_certificate_bytes"]) is int
            and 1<=limits["max_certificate_bytes"]<=MAX_CERTIFICATE,"invalid_decision_limits")
    obj=dict(decisions=sorted(d),uncertainties=sorted(u),costs=costs,
             weights=[dict(enabled=_names(ids,m),weight=str(weight_by_mask[m])) for m in masks],
             constraints=c,objectives=objectives,limits=limits)
    return obj


def seal_decision(experiment_approval,spec):
    """Prepare an exact decision policy for independent operator review."""
    normalised=_normalise(experiment_approval,spec)
    raw=canonical(dict(schema=PLAN,experiment_sha256=sha256(experiment_approval),spec=normalised))
    require(len(raw)<=MAX_POLICY,"decision_policy_limit")
    return raw


def _approved(policy,experiment_approval,trusted_sha256):
    require(type(policy) is bytes and 0<len(policy)<=MAX_POLICY,"decision_policy_limit")
    require(isinstance(trusted_sha256,str) and sha256(policy)==trusted_sha256,"decision_approval_mismatch")
    try:
        obj=_json(policy)
        require(isinstance(obj,dict) and set(obj)=={"schema","experiment_sha256","spec"}
                and obj["schema"]==PLAN,"invalid_decision_policy")
        require(type(experiment_approval) is bytes and 0<len(experiment_approval)<=MAX_APPROVAL,
                "experiment_plan_limit")
        require(obj["experiment_sha256"]==sha256(experiment_approval),"decision_experiment_mismatch")
        expected=seal_decision(experiment_approval,obj["spec"])
        require(expected==policy,"decision_policy_mismatch")
        return obj
    except (CapabilityDenied,KeyError,TypeError,ValueError,RecursionError):
        raise DecisionDenied("invalid_decision_policy") from None


def _metrics(row):
    return {k:Fraction(row["metrics"][k]) for k in METRICS}


def _order(row,objectives):
    m=_metrics(row)
    return tuple(-m[k] if k in ("maximin","expected_margin") else m[k] for k in objectives)


def _dominates(a,b):
    left,right=_order(a,METRICS),_order(b,METRICS)
    return all(x<=y for x,y in zip(left,right)) and any(x<y for x,y in zip(left,right))


def _solve(spec,ids,experiment,deadline):
    """Exhaustively compare every admissible decision under every uncertainty state."""
    controls=_masks(ids,set(spec["decisions"]))
    worlds=_masks(ids,set(spec["uncertainties"]))
    weights={mask:Fraction(row["weight"]) for mask,row in zip(worlds,spec["weights"])}
    rows={r["mask"]:r for r in experiment["scenarios"]}
    require(set(rows)==set(range(1<<len(ids))),"experiment_scenario_mismatch")
    budget=Fraction(spec["constraints"]["max_cost"])
    minimum=Fraction(spec["constraints"]["min_margin"])
    require_holds=spec["constraints"]["require_holds"]
    costs={m:sum((Fraction(spec["costs"][name]) for name in _names(ids,m)),Fraction(0))
           for m in controls}
    eligible=[m for m in controls if costs[m]<=budget]
    # Oracle is a *per-world* benchmark over budget-eligible controls.
    # It is not a robustly feasible decision or a claim that uncertainty
    # can actually be observed before acting.
    oracle={}
    for u in worlds:
        deadline.check()
        best=max(Fraction(rows[m|u]["margin"]) for m in eligible)
        oracle[u]=(best,[m for m in eligible if Fraction(rows[m|u]["margin"])==best])
    candidates=[]
    for m in controls:
        deadline.check()
        samples=[];margins=[];regrets=[];violations=[]
        if costs[m]>budget:
            violations.append(dict(code="cost_budget",actual=str(costs[m]),limit=str(budget)))
        for u in worlds:
            r=rows[m|u];v=Fraction(r["margin"]);regret=oracle[u][0]-v
            # Over-budget choices are not comparable with the budget oracle:
            # record null regret rather than allowing negative regret.
            regret_value=regret if m in eligible else None
            margins.append(v)
            if regret_value is not None:regrets.append(regret_value)
            samples.append(dict(uncertainty_mask=u,scenario_mask=m|u,weight=str(weights[u]),
                         margin=str(v),holds=r["holds"],regret=str(regret_value) if regret_value is not None else None))
            if v<minimum:violations.append(dict(code="margin_floor",uncertainty_mask=u,
                                               actual=str(v),limit=str(minimum)))
            if require_holds and not r["holds"]:
                violations.append(dict(code="claim_false",uncertainty_mask=u))
        metrics=dict(maximin=str(min(margins)),expected_margin=str(sum(
                   (weights[u]*v for u,v in zip(worlds,margins)),Fraction(0))),
                   minimax_regret=str(max(regrets)) if regrets else None,min_cost=str(costs[m]))
        candidates.append(dict(decision_mask=m,enabled=_names(ids,m),feasible=not violations,
                        violations=violations,metrics=metrics,scenarios=samples,
                        worst_case_masks=[u for u,v in zip(worlds,margins) if v==min(margins)],
                        worst_regret_masks=[u for u,v in zip(worlds,regrets) if v==max(regrets)] if regrets else []))
    feasible=[c for c in candidates if c["feasible"]]
    objectives=spec["objectives"]
    ranked=sorted(feasible,key=lambda c:(_order(c,objectives),c["decision_mask"]))
    frontier=[]
    for c in candidates:
        if not c["feasible"]:
            c["dominated_by"]=[];c["comparison_to_selected"]=dict(status="infeasible")
            continue
        dominated_by=sorted(other["decision_mask"] for other in feasible if _dominates(other,c))
        c["dominated_by"]=dominated_by
        if not dominated_by:frontier.append(c["decision_mask"])
    selected=ranked[0] if ranked else None
    optimal=[]
    if selected is not None:
        optimal=[c["decision_mask"] for c in ranked if _order(c,objectives)==_order(selected,objectives)]
        for c in ranked:
            if c["decision_mask"]==selected["decision_mask"]:
                c["comparison_to_selected"]=dict(status="selected")
            elif _order(c,objectives)==_order(selected,objectives):
                c["comparison_to_selected"]=dict(status="objective_tie")
            else:
                key=next(k for k in objectives if c["metrics"][k]!=selected["metrics"][k])
                c["comparison_to_selected"]=dict(status="inferior",criterion=key,
                    candidate=c["metrics"][key],selected=selected["metrics"][key])
    return dict(status="optimal" if selected is not None else "infeasible",
                selected_mask=selected["decision_mask"] if selected else None,
                optimal_masks=optimal,ranking=[c["decision_mask"] for c in ranked],
                pareto_frontier=sorted(frontier),objectives=objectives,
                uncertainty=[dict(mask=u,enabled=_names(ids,u),weight=str(weights[u]),
                    oracle_margin=str(oracle[u][0]),oracle_masks=oracle[u][1]) for u in worlds],
                candidates=candidates)


def _construct(policy,experiment_approval,experiment_certificate,before,after,trusted_sha256,cancel_event):
    start=time.monotonic()
    obj=_approved(policy,experiment_approval,trusted_sha256)
    spec=obj["spec"];deadline=_Deadline(start,spec["limits"]["timeout_ms"],cancel_event)
    try:
        deadline.check()
        try:
            checked=verify_experiment(experiment_certificate,experiment_approval,before,after,
                          trusted_sha256=obj["experiment_sha256"],cancel_event=deadline)
        except ExperimentDenied as exc:
            deadline.check()
            raise DecisionDenied(exc.code,exc.scenario,exc.stage) from None
        deadline.check()
        experiment=json.loads(experiment_certificate)
        ids=_experiment_factors(experiment_approval)
        synthesis=_solve(spec,ids,experiment,deadline)
        raw=canonical(dict(schema=CERTIFICATE,decision_sha256=trusted_sha256,
             experiment_sha256=obj["experiment_sha256"],experiment_certificate_sha256=checked["certificate_sha256"],
             target=experiment["target"],target_query=experiment["target_query"],**synthesis))
        require(len(raw)<=spec["limits"]["max_certificate_bytes"],"decision_certificate_limit")
        deadline.check()
        return raw
    except _Stop as exc:
        raise DecisionDenied("decision_deadline" if str(exc)=="workflow_deadline" else str(exc)) from None


def synthesize_decision(policy,experiment_approval,experiment_certificate,before,after,*,trusted_sha256,cancel_event=None):
    """Return the complete exact optimality/feasibility certificate or raise."""
    return _construct(policy,experiment_approval,experiment_certificate,before,after,trusted_sha256,cancel_event)


def verify_decision(certificate,policy,experiment_approval,experiment_certificate,before,after,*,trusted_sha256,cancel_event=None):
    """Independently regenerate all evidence and the exact decision certificate."""
    require(type(certificate) is bytes and 0<len(certificate)<=MAX_CERTIFICATE,"decision_certificate_limit")
    expected=_construct(policy,experiment_approval,experiment_certificate,before,after,trusted_sha256,cancel_event)
    require(certificate==expected,"decision_certificate_mismatch")
    obj=json.loads(expected)
    return dict(verified=True,certificate_sha256=sha256(expected),status=obj["status"],
                selected_mask=obj["selected_mask"],candidates=len(obj["candidates"]))


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    sub=ap.add_subparsers(dest="command",required=True)
    p=sub.add_parser("seal");p.add_argument("experiment_approval",type=Path)
    p.add_argument("spec",type=Path);p.add_argument("--out",type=Path,required=True)
    for command in ("run","verify"):
        p=sub.add_parser(command)
        p.add_argument("policy",type=Path);p.add_argument("experiment_approval",type=Path)
        p.add_argument("experiment_certificate",type=Path)
        p.add_argument("--trust-sha256",required=True)
        for side in ("before","after"):
            p.add_argument("--"+side+"-plan",type=Path,required=True)
            p.add_argument("--"+side+"-bind",action="append",default=[],metavar="ALIAS=FILE")
        if command=="verify":p.add_argument("certificate",type=Path)
        else:p.add_argument("--out",type=Path,required=True)
    args=ap.parse_args()
    try:
        experiment_approval=_read(args.experiment_approval,MAX_APPROVAL)
        if args.command=="seal":
            raw=seal_decision(experiment_approval,_json(_read(args.spec,MAX_POLICY)))
            result=dict(decision_sha256=sha256(raw),policy=json.loads(raw))
        else:
            policy=_read(args.policy,MAX_POLICY)
            experiment=_read(args.experiment_certificate,MAX_EXPERIMENT_CERTIFICATE)
            def endpoint(side):
                return Endpoint(_read(getattr(args,side+"_plan"),MAX_PLAN),_bindings(getattr(args,side+"_bind")))
            values=(policy,experiment_approval,experiment,endpoint("before"),endpoint("after"))
            if args.command=="run":
                raw=synthesize_decision(*values,trusted_sha256=args.trust_sha256)
                obj=json.loads(raw)
                result=dict(certificate_sha256=sha256(raw),status=obj["status"],selected_mask=obj["selected_mask"])
            else:
                result=verify_decision(_read(args.certificate,MAX_CERTIFICATE),*values,trusted_sha256=args.trust_sha256)
        if args.command!="verify":
            with args.out.open("xb") as f:f.write(raw)
        print(json.dumps(result,indent=2))
    except (DecisionDenied,CapabilityDenied,ValueError,OSError) as exc:
        ap.error(str(exc))


if __name__=="__main__":main()
