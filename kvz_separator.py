"""Discover bounded decision separators and reuse certified conditional frontiers."""
import argparse
from itertools import combinations
import json
from pathlib import Path
import time

from kvz_capabilities import CapabilityDenied,_json,_read,canonical,sha256
from kvz_integer_verify import seal_integer
from kvz_decompose import search_part,compose
from kvz_separator_verify import (CERTIFICATE,MAX_SEPARATOR,MAX_BOUNDARY,MAX_PLAN,MAX_PROOF,
    ExactIntegerModel,Part,approved,Deadline,Meter,size,structure,boundary_domain,assignments,
    exclusion,winner,summary,OptimizationDenied,require,verify_separator)


def choose_separator(model,deadline):
    """Deterministic cost heuristic, not a minimum-separator claim."""
    original,_=structure(model,())
    def estimate(separator,parts):
        cases=size(boundary_domain(model,separator))
        spaces=[size(tuple(model.initial[i] for i in p.indexes)) for p in parts]
        # The projected context is the unit of reusable local work.
        local=sum(n*size(p.domain) for n,p in zip(spaces,parts))
        return (local+cases*(len(parts)+1),max(spaces),cases,len(separator),separator)
    best=();score=estimate((),original)
    candidates=[i for i,(lo,hi) in enumerate(model.initial) if 1<hi-lo+1<=MAX_BOUNDARY]
    for k in range(1,MAX_SEPARATOR+1):
        for separator in combinations(candidates,k):
            deadline.check()
            if len(separator)>=len(model.names) or size(boundary_domain(model,separator))>MAX_BOUNDARY:continue
            parts,_=structure(model,separator)
            # Require actual fragmentation, not merely conditioning away
            # an already independent variable.
            if len(parts)<=len(original):continue
            s=estimate(separator,parts)
            if s<score:score=s;best=separator
    return best


def solve_separator(approval,*,trusted_sha256,cancel_event=None):
    start=time.monotonic();obj=approved(approval,trusted_sha256)
    limits=obj["limits"];deadline=Deadline(start,limits["timeout_ms"],cancel_event)
    deadline.check()
    model=ExactIntegerModel(obj);meter=Meter(limits,deadline)
    separator=choose_separator(model,deadline)
    parts,boundary_rows=structure(model,separator)
    domain=boundary_domain(model,separator)
    records=[dict(variables=list(p.names),interface=list(p.interface),contexts=[]) for p in parts]
    lookup=[{} for _ in parts];cache=[[] for _ in parts]
    boundary_view=Part(model,separator,[])
    cases=[];proofs=uses=nodes=pairs=excluded=peak=0;best=None
    for values in assignments(domain):
        meter.charge()
        point=boundary_view.point(values)
        denied=exclusion(model,point,boundary_rows)
        if denied is not None:
            case=dict(boundary=list(values),**denied)
            meter.record(case);cases.append(case);excluded+=1;continue
        left=[point];ids=separator;refs=[];stages=[]
        for i,part in enumerate(parts):
            key=part.project(separator,values)
            if key not in lookup[i]:
                right,record,stats=search_part(part.condition(key),meter)
                ref=len(cache[i]);lookup[i][key]=ref;cache[i].append(right)
                records[i]["contexts"].append(dict(values=list(key),certificate=record))
                meter.record(list(key))
                nodes+=stats["proof_nodes"];proofs+=1;peak=max(peak,len(right))
            else:
                ref=lookup[i][key];right=cache[i][ref]
            refs.append(ref);uses+=1
            left,ids,stage,stats=compose(model,left,ids,right,part,meter)
            stages.append(stage);pairs+=stats["pairs"];peak=max(peak,len(left))
        require(ids==tuple(range(len(model.names))),"separator_partition_invariant")
        candidate=winner(model,left)
        if candidate is not None and (best is None or model.score(candidate)>model.score(best)):
            best=candidate
        case=dict(boundary=list(values),kind="compose",contexts=refs,stages=stages)
        meter.record(dict(boundary=list(values),contexts=refs))
        cases.append(case)
    stats=summary(model,separator,parts,len(cases),excluded,proofs,uses,nodes,pairs,peak,meter)
    raw=canonical(dict(schema=CERTIFICATE,model_sha256=trusted_sha256,
                       status="optimal" if best is not None else "infeasible",winner=model.witness(best) if best is not None else None,
                       separator=[model.names[i] for i in separator],components=records,cases=cases,summary=stats))
    require(len(raw)<=limits["max_proof_bytes"],"separator_proof_limit")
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
            raw=solve_separator(_read(a.approval,MAX_PLAN),trusted_sha256=a.trust_sha256)
            cert=json.loads(raw)
            result=dict(certificate_sha256=sha256(raw),status=cert["status"],winner=cert["winner"],summary=cert["summary"])
        else:
            result=verify_separator(_read(a.certificate,MAX_PROOF),_read(a.approval,MAX_PLAN),trusted_sha256=a.trust_sha256)
        if a.command!="verify":
            with a.out.open("xb") as f:f.write(raw)
        print(json.dumps(result,indent=2))
    except (OptimizationDenied,CapabilityDenied,ValueError,OSError) as exc:p.error(str(exc))


if __name__=="__main__":main()
