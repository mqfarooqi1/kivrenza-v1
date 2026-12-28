"""Generate exact multi-row integer cuts and certify robust decisions."""
import argparse
from fractions import Fraction
from itertools import combinations
import json
from pathlib import Path
import time

from kvz_capabilities import CapabilityDenied, _json, _read, canonical, sha256
from kvz_integer_verify import seal_integer
from kvz_constraint import Search
from kvz_multi_verify import (CutModel,CERTIFICATE,MAX_CUTS,MAX_PLAN,MAX_PROOF,
    approved,Deadline,OptimizationDenied,require,verify_multi)

MAX_ATTEMPTS=2048


def generate_cuts(model,deadline,limits):
    """Bounded heuristic: half-sum CG cuts, then signed pair elimination.

    Exact validity is entirely separate from the heuristic. When the fixed
    candidate cap is reached, search proceeds with the available cuts.
    """
    records=[]
    attempts=0
    base=sorted(model.forms)
    cap=min(MAX_CUTS,max(0,limits["max_nodes"]-1))
    best={}
    for a,b in model.forms.values():
        best[a]=min(best.get(a,b),b)
    def add(weights):
        nonlocal attempts
        if attempts>=MAX_ATTEMPTS or len(records)>=cap:
            return False
        deadline.check()
        attempts+=1
        sources=[dict(row=k,multiplier=str(v)) for k,v in sorted(weights.items())]
        try:
            form,_=model.combine(sources)
        except OptimizationDenied as exc:
            if exc.code=="cut_arithmetic_limit" or exc.code=="invalid_cut_multiplier":
                return False
            raise
        a,b=form
        # Skip rows already valid throughout the initial box or dominated by
        # a known row of the same normalized direction.
        maximum=sum(v*(hi if v>=0 else lo) for v,(lo,hi) in zip(a,model.initial))
        if maximum<=b or a in best and best[a]<=b:
            return False
        name=f"cut:{len(records):03d}"
        record=model.payload(name,sources,form)
        if sum(len(canonical(r)) for r in records)+len(canonical(record))>limits["max_proof_bytes"]:
            return False
        model.add_cut(record)
        records.append(record)
        best[a]=b
        return True

    # Three half-weight rows with parity cancellation produce an integer
    # left side; an odd summed RHS gives a genuine rounding cut.
    parity={k:sum((v%2)<<i for i,v in enumerate(model.forms[k][0])) for k in base}
    by_parity={}
    for k in base:
        by_parity.setdefault(parity[k],[]).append(k)
    for x,y in combinations(base,2):
        deadline.check()
        if len(records)>=cap or attempts>=MAX_ATTEMPTS:break
        if not parity[x] or not parity[y] or parity[x]==parity[y]:continue
        for z in by_parity.get(parity[x]^parity[y],[]):
            if z<=y:continue
            if (model.forms[x][1]+model.forms[y][1]+model.forms[z][1])%2:
                add({x:Fraction(1,2),y:Fraction(1,2),z:Fraction(1,2)})
            if len(records)>=cap or attempts>=MAX_ATTEMPTS:break

    # Directly opposed directions can yield a zero-row contradiction; give
    # these priority, including newly generated cuts and original rows.
    def opposites():
        keys=sorted(model.forms)
        lookup={}
        for k in keys:
            lookup.setdefault(model.forms[k][0],[]).append(k)
        for x in keys:
            a,b=model.forms[x]
            if not any(a):continue
            for y in lookup.get(tuple(-v for v in a),[]):
                if x<y and b+model.forms[y][1]<0:
                    if add({x:Fraction(1),y:Fraction(1)}):
                        return True
        return False
    if opposites():
        return records

    # Two passes allow cuts to become parents. Each pass is bounded and
    # deterministic; prioritize derived rows so chained reasoning is useful.
    for _ in range(2):
        keys=sorted(model.forms,key=lambda k:(k in model.original,k))
        for x,y in combinations(keys,2):
            if len(records)>=cap or attempts>=MAX_ATTEMPTS:return records
            a,b=model.forms[x][0],model.forms[y][0]
            for i,(v,w) in enumerate(zip(a,b)):
                if v*w>=0:continue
                # Cancel one coordinate via positive reciprocal weights.
                if add({x:Fraction(1,abs(v)),y:Fraction(1,abs(w))}):
                    if not any(model.forms[records[-1]["id"]][0]) or opposites():
                        return records
                if len(records)>=cap or attempts>=MAX_ATTEMPTS:return records
    return records


def solve_multi(approval,*,trusted_sha256,cancel_event=None):
    start=time.monotonic()
    obj=approved(approval,trusted_sha256)
    limits=obj["limits"]
    deadline=Deadline(start,limits["timeout_ms"],cancel_event)
    model=CutModel(obj)
    cuts=generate_cuts(model,deadline,limits)
    search=Search(model,limits,deadline)
    search.visited=len(cuts)
    winner,proof,stats,used=search.run(model.rules,optimize=True)
    core=None
    if winner is None:
        active=model.roots(used)
        witnesses={}
        for row in sorted(active):
            if row not in active:continue
            candidate,trial_proof,trial_stats,trial_used=search.run(model.eligible(active-{row}),optimize=False)
            if candidate is None:
                active=model.roots(trial_used)
                proof,stats=trial_proof,trial_stats
            else:
                witnesses[row]=dict(zip(model.names,candidate))
        require(active and active<=witnesses.keys(),"constraint_core_invariant")
        core=dict(rows=sorted(active),removal_witnesses={k:witnesses[k] for k in sorted(active)})
        # Only retain cut derivations whose entire dependency set belongs to
        # the final core. Descendants therefore retain all their parents.
        cuts=[c for c in cuts if model.support[c["id"]] <= active]
    stats["derived_cuts"]=len(cuts)
    stats["certificate_nodes"]=len(cuts)+len(proof)
    raw=canonical(dict(schema=CERTIFICATE,model_sha256=trusted_sha256,status="optimal" if winner is not None else "infeasible",
                       winner=model.witness(winner) if winner is not None else None,core=core,cuts=cuts,proof=proof,summary=stats))
    require(len(raw)<=limits["max_proof_bytes"],"multi_proof_limit")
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
            raw=solve_multi(_read(a.approval,MAX_PLAN),trusted_sha256=a.trust_sha256)
            c=json.loads(raw)
            result=dict(certificate_sha256=sha256(raw),status=c["status"],winner=c["winner"],core=c["core"],cuts=c["cuts"],summary=c["summary"])
        else:
            result=verify_multi(_read(a.certificate,MAX_PROOF),_read(a.approval,MAX_PLAN),trusted_sha256=a.trust_sha256)
        if a.command!="verify":
            with a.out.open("xb") as f:f.write(raw)
        print(json.dumps(result,indent=2))
    except (OptimizationDenied,CapabilityDenied,ValueError,OSError) as exc:
        p.error(str(exc))


if __name__=="__main__":
    main()
