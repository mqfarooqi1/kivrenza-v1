"""Exact, approved factorial counterfactual experiments on certified workflows."""
import argparse
from dataclasses import dataclass
from fractions import Fraction
import json
from pathlib import Path
import time

import kivrenza_comparison_verify as comparison
from kvz_capabilities import CapabilityDenied, _bindings, _json, _read, canonical, sha256
from kvz_workflow import (WorkflowDenied, MAX_PLAN, _assets, _id, _Deadline, _Stop,
                          approved_workflow, seal_workflow, _certify, IncrementalWorkflow)

PLAN="kivrenza.counterfactual-plan/1"
CERTIFICATE="kivrenza.counterfactual-certificate/1"
MAX_FACTORS=4
MAX_APPROVAL=128*1024
MAX_CERTIFICATE=8*1024*1024
_QUERY=("group","field","target","reference","operator")


class ExperimentDenied(Exception):
    def __init__(self,code,scenario=None,stage=None):
        self.code,self.scenario,self.stage=code,scenario,stage
        super().__init__(code)


@dataclass(frozen=True)
class Endpoint:
    plan: bytes
    assets: dict


def require(ok,code):
    if not ok:raise ExperimentDenied(code)


def _endpoint(endpoint):
    require(type(endpoint) is Endpoint and type(endpoint.plan) is bytes,"invalid_endpoint")
    try:
        assets=_assets(endpoint.assets)
        obj=approved_workflow(endpoint.plan,assets,sha256(endpoint.plan))
    except WorkflowDenied as exc:
        raise ExperimentDenied(exc.code,stage=exc.stage) from None
    return obj,assets


def _factor_list(spec,changed_assets,changed_contracts):
    factors=spec["factors"]
    require(isinstance(factors,list) and 1<=len(factors)<=MAX_FACTORS,"factor_limit")
    ids=set();seen_assets=set();seen_contracts=set();out=[]
    for factor in factors:
        require(isinstance(factor,dict) and set(factor)=={"id","assets","contracts"}
                and _id(factor["id"]) and factor["id"] not in ids,"invalid_factor")
        a,c=factor["assets"],factor["contracts"]
        require(isinstance(a,list) and isinstance(c,list) and (a or c)
                and all(isinstance(x,str) for x in a+c),"invalid_factor")
        aset,cset=set(a),set(c)
        require(len(aset)==len(a) and len(cset)==len(c)
                and aset<=changed_assets and cset<=changed_contracts
                and not seen_assets&aset and not seen_contracts&cset,"factor_partition")
        ids.add(factor["id"]);seen_assets.update(aset);seen_contracts.update(cset)
        out.append(dict(id=factor["id"],assets=sorted(aset),contracts=sorted(cset)))
    require(seen_assets==changed_assets and seen_contracts==changed_contracts,"factor_partition")
    return sorted(out,key=lambda v:v["id"])


def _compile(before,after,spec,check=lambda:None):
    """Build every hybrid from exact endpoint bytes; no implicit path resolution."""
    check()
    left,a=_endpoint(before);right,b=_endpoint(after)
    require(isinstance(spec,dict) and set(spec)=={"factors","target","limits"},"invalid_experiment")
    limits=spec["limits"]
    require(isinstance(limits,dict) and set(limits)=={"timeout_ms","max_certificate_bytes"}
            and type(limits["timeout_ms"]) is int and 1<=limits["timeout_ms"]<=600000
            and type(limits["max_certificate_bytes"]) is int
            and 1<=limits["max_certificate_bytes"]<=MAX_CERTIFICATE,"invalid_experiment_limits")
    ls={s["id"]:s for s in left["stages"]};rs={s["id"]:s for s in right["stages"]}
    require(a.keys()==b.keys() and ls.keys()==rs.keys() and left["limits"]==right["limits"],
            "unsupported_endpoint_structure")
    require(all(canonical({k:v for k,v in ls[sid].items() if k!="contract"})==
                canonical({k:v for k,v in rs[sid].items() if k!="contract"}) for sid in ls),
            "unsupported_endpoint_structure")
    changed_assets={k for k in a if a[k]!=b[k]}
    changed_contracts={k for k in ls if canonical(ls[k]["contract"])!=canonical(rs[k]["contract"])}
    factors=_factor_list(spec,changed_assets,changed_contracts)
    target=spec["target"]
    require(isinstance(target,dict) and set(target)=={"stage","measure"}
            and _id(target["stage"]) and target["stage"] in ls
            and isinstance(target["measure"],str),"invalid_experiment_target")
    measure=target["measure"];sid=target["stage"]
    query=None;scenarios=[];compiled=[]
    for mask in range(1<<len(factors)):
        check()
        assets=dict(a);stages=dict(ls);chosen=[]
        for i,f in enumerate(factors):
            if mask&(1<<i):
                chosen.append(f["id"])
                for alias in f["assets"]:assets[alias]=b[alias]
                for stage in f["contracts"]:stages[stage]=rs[stage]
        try:
            plan=seal_workflow(dict(limits=left["limits"],stages=list(stages.values())),assets)
            _,question=comparison.parse_program(assets[stages[sid]["program"]])
        except (WorkflowDenied,ValueError,UnicodeError,RecursionError) as exc:
            raise ExperimentDenied("invalid_hybrid",mask,getattr(exc,"stage",None)) from None
        identity={k:question[k] for k in _QUERY}
        require(measure in question["measures"],"target_measure_missing")
        if query is None:query=identity
        require(query==identity,"target_query_changed")
        row=dict(mask=mask,factors=chosen,workflow_sha256=sha256(plan))
        scenarios.append(row)
        compiled.append((row,plan,assets))
    require(compiled[0][1]==before.plan and compiled[-1][1]==after.plan,"endpoint_reconstruction_mismatch")
    approval=canonical(dict(schema=PLAN,before_sha256=sha256(before.plan),after_sha256=sha256(after.plan),
                spec=dict(factors=factors,target=target,limits=limits),target_query=query,scenarios=scenarios))
    require(len(approval)<=MAX_APPROVAL,"experiment_plan_limit")
    return approval,query,compiled


def seal_experiment(before,after,spec):
    """Return the exact manifest for operator review; sealing is not approval."""
    return _compile(before,after,spec)[0]


def _approved(approval,before,after,trusted_sha256,start,cancel_event):
    require(type(approval) is bytes and 0<len(approval)<=MAX_APPROVAL,"experiment_plan_limit")
    require(isinstance(trusted_sha256,str) and sha256(approval)==trusted_sha256,"experiment_approval_mismatch")
    try:
        obj=_json(approval)
        require(isinstance(obj,dict) and set(obj)=={"schema","before_sha256","after_sha256","spec",
                    "target_query","scenarios"} and obj["schema"]==PLAN,"invalid_experiment_plan")
        limits=obj["spec"]["limits"]
        timeout=limits["timeout_ms"]
        require(type(timeout) is int and 1<=timeout<=600000,"invalid_experiment_limits")
    except (CapabilityDenied,KeyError,TypeError,ValueError,RecursionError):
        raise ExperimentDenied("invalid_experiment_plan") from None
    deadline=_Deadline(start,timeout,cancel_event)
    expected,query,compiled=_compile(before,after,obj["spec"],deadline.check)
    require(approval==expected,"experiment_asset_or_plan_mismatch")
    return obj,query,compiled,deadline


def _subsets(mask):
    """Enumerate all proper submasks, including zero, without duplicates."""
    sub=(mask-1)&mask
    while True:
        yield sub
        if sub==0:return
        sub=(sub-1)&mask


def _attribute(rows,factors):
    """Exact factorial decomposition and Shapley allocation of the margin."""
    margins=[Fraction(row["margin"]) for row in rows]
    effects=[margins[0]]
    for mask in range(1,len(rows)):
        effects.append(margins[mask]-sum((effects[sub] for sub in _subsets(mask)),Fraction(0)))
    ids=[f["id"] for f in factors]
    terms=[];allocations={k:Fraction(0) for k in ids}
    for mask,effect in enumerate(effects[1:],1):
        members=[name for i,name in enumerate(ids) if mask&(1<<i)]
        terms.append(dict(mask=mask,factors=members,effect=str(effect)))
        for name in members:allocations[name]+=effect/len(members)
    delta=margins[-1]-margins[0]
    require(sum(allocations.values(),Fraction(0))==delta,"attribution_invariant")
    flipped=[m for m in range(1,len(rows)) if rows[m]["holds"]!=rows[0]["holds"]]
    minimal=[m for m in flipped if not any(rows[s]["holds"]!=rows[0]["holds"] for s in _subsets(m))]
    edges=[]
    for mask in range(len(rows)):
        for i,name in enumerate(ids):
            if mask&(1<<i):continue
            new=mask|(1<<i)
            if rows[mask]["holds"]!=rows[new]["holds"]:
                edges.append(dict(before_mask=mask,after_mask=new,factor=name,
                                  before_holds=rows[mask]["holds"],after_holds=rows[new]["holds"]))
    return dict(baseline_margin=str(margins[0]),final_margin=str(margins[-1]),delta=str(delta),
                baseline_holds=rows[0]["holds"],final_holds=rows[-1]["holds"],effects=terms,
                shapley={k:str(v) for k,v in allocations.items()},
                minimal_flip_sets=[rows[m]["factors"] for m in minimal],
                minimum_flip_size=min((len(rows[m]["factors"]) for m in minimal),default=None),
                truth_transition_edges=edges)


def _evaluate(approval,before,after,trusted_sha256,execute,cancel_event):
    start=time.monotonic()
    try:
        obj,query,compiled,deadline=_approved(approval,before,after,trusted_sha256,start,cancel_event)
        session=IncrementalWorkflow() if execute else None
        rows=[]
        sid=obj["spec"]["target"]["stage"];measure=obj["spec"]["target"]["measure"]
        for row,plan,assets in compiled:
            deadline.check()
            h=row["workflow_sha256"]
            try:
                if execute:
                    result=session.run(plan,assets,trusted_sha256=h,cancel_event=deadline)
                    deadline.check()
                    if result["status"]!="completed":
                        raise ExperimentDenied("scenario_"+result["reason"],row["mask"],result.get("stage"))
                    package=result["package"]
                else:
                    approved=approved_workflow(plan,assets,h)
                    inner=_Deadline(time.monotonic(),approved["limits"]["timeout_ms"],deadline)
                    package=_certify(approved,assets,h,inner,False)
                    deadline.check()
            except WorkflowDenied as exc:
                deadline.check()
                raise ExperimentDenied("scenario_"+exc.code,row["mask"],exc.stage) from None
            except _Stop as exc:
                deadline.check()
                raise ExperimentDenied("scenario_"+str(exc),row["mask"]) from None
            stage=next(s for s in json.loads(package)["stages"] if s["id"]==sid)
            claim=stage["claim"];answer=claim["result"]["answers"][measure]
            require({k:claim["comparison"][k] for k in _QUERY}==query,"target_query_changed")
            values=answer["values"];x,y=(Fraction(values[query[k]]) for k in ("target","reference"))
            margin=(y-x if query["operator"]=="<" else x-y)
            require(answer["holds"]==(margin>0),"target_margin_invariant")
            rows.append(dict(row,package_sha256=sha256(package),claim_sha256=sha256(canonical(claim)),
                             input_sha256=stage["input"]["sha256"],values=values,
                             margin=str(margin),holds=answer["holds"]))
        result=canonical(dict(schema=CERTIFICATE,experiment_sha256=trusted_sha256,target=obj["spec"]["target"],
                        target_query=query,scenarios=rows,attribution=_attribute(rows,obj["spec"]["factors"])))
        require(len(result)<=obj["spec"]["limits"]["max_certificate_bytes"],"experiment_certificate_limit")
        deadline.check()
        return result
    except _Stop as exc:
        raise ExperimentDenied("experiment_deadline" if str(exc)=="workflow_deadline" else str(exc)) from None


def run_experiment(approval,before,after,*,trusted_sha256,cancel_event=None):
    """Run the approved combinations and release one exact certificate or none."""
    return _evaluate(approval,before,after,trusted_sha256,True,cancel_event)


def verify_experiment(certificate,approval,before,after,*,trusted_sha256,cancel_event=None):
    """Independently reconstruct each scenario and all arithmetic, without the interpreter."""
    require(type(certificate) is bytes and 0<len(certificate)<=MAX_CERTIFICATE,"experiment_certificate_limit")
    expected=_evaluate(approval,before,after,trusted_sha256,False,cancel_event)
    require(certificate==expected,"experiment_certificate_mismatch")
    return dict(verified=True,certificate_sha256=sha256(expected),
                scenarios=len(json.loads(expected)["scenarios"]))


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    sub=ap.add_subparsers(dest="command",required=True)
    for command in ("seal","run","verify"):
        p=sub.add_parser(command)
        for side in ("before","after"):
            p.add_argument("--"+side+"-plan",type=Path,required=True)
            p.add_argument("--"+side+"-bind",action="append",default=[],metavar="ALIAS=FILE")
        if command=="seal":p.add_argument("spec",type=Path)
        else:
            p.add_argument("approval",type=Path)
            p.add_argument("--trust-sha256",required=True)
        if command=="verify":p.add_argument("certificate",type=Path)
        else:p.add_argument("--out",type=Path,required=True)
    args=ap.parse_args()
    try:
        def endpoint(side):
            return Endpoint(_read(getattr(args,side+"_plan"),MAX_PLAN),
                            _bindings(getattr(args,side+"_bind")))
        before,after=endpoint("before"),endpoint("after")
        if args.command=="seal":
            raw=seal_experiment(before,after,_json(_read(args.spec,MAX_APPROVAL)))
            result=dict(experiment_sha256=sha256(raw),approval=json.loads(raw))
        elif args.command=="run":
            raw=run_experiment(_read(args.approval,MAX_APPROVAL),before,after,trusted_sha256=args.trust_sha256)
            result=dict(certificate_sha256=sha256(raw),scenarios=len(json.loads(raw)["scenarios"]))
        else:
            result=verify_experiment(_read(args.certificate,MAX_CERTIFICATE),_read(args.approval,MAX_APPROVAL),
                                     before,after,trusted_sha256=args.trust_sha256)
        if args.command!="verify":
            with args.out.open("xb") as f:f.write(raw)
        print(json.dumps(result,indent=2))
    except (ExperimentDenied,CapabilityDenied,ValueError,OSError) as exc:
        ap.error(str(exc))


if __name__=="__main__":
    main()
