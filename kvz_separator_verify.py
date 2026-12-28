"""Independent checker for separator-conditioned frontier proofs."""
from fractions import Fraction
from itertools import product
import json
import time

from kvz_capabilities import CapabilityDenied,_json,canonical,sha256
from kvz_decompose_verify import (ExactIntegerModel,Part,approved,Deadline,Meter,size,
    dot,verify_local,verify_stage,winner,OptimizationDenied,require,MAX_PLAN,MAX_PROOF)

CERTIFICATE="kivrenza.separator-proof/1"
MAX_SEPARATOR=2
MAX_BOUNDARY=64


class ConditionalPart:
    def __init__(self,model,indexes,rows,separator):
        self.model=model
        self.indexes=tuple(indexes)
        self.names=tuple(model.names[i] for i in indexes)
        self.rows=rows
        self.scope=tuple(i for i in separator if any(a[i] for _,a,_ in rows))
        self.interface=tuple(model.names[i] for i in self.scope)
        self.domain=tuple(model.initial[i] for i in self.scope)

    def project(self,separator,boundary):
        fixed=dict(zip(separator,boundary))
        return tuple(fixed[i] for i in self.scope)

    def condition(self,values):
        # Keep the original row identifier; shift its RHS by exactly the
        # contributions of the boundary variables appearing in that row.
        local=[(k,a,b-dot(tuple(a[i] for i in self.scope),values)) for k,a,b in self.rows]
        return Part(self.model,self.indexes,local)


def structure(model,separator):
    """Rebuild residual connectivity from every explicit signed row."""
    removed=set(separator)
    rest=[i for i in range(len(model.names)) if i not in removed]
    require(rest,"invalid_separator")
    parent={i:i for i in rest}
    def root(i):
        while i!=parent[i]:i=parent[i]
        return i
    for _,a,_ in model.rows[1:]:
        members=[i for i in rest if a[i]]
        if members:
            first=root(members[0])
            for i in members[1:]:parent[root(i)]=first
    groups={}
    for i in rest:groups.setdefault(root(i),[]).append(i)
    groups=sorted(groups.values(),key=lambda g:g[0])
    parts=[]
    boundary_rows=[]
    for k,a,b in model.rows[1:]:
        if not any(a[i] for i in rest):
            boundary_rows.append((k,tuple(a[i] for i in separator),b))
    for g in groups:
        rows=[r for r in model.rows[1:] if any(r[1][i] for i in g)]
        require(all(not any(a[i] for i in rest if i not in g) for _,a,_ in rows),"separator_partition_invariant")
        parts.append(ConditionalPart(model,g,rows,separator))
    return parts,boundary_rows


def boundary_domain(model,separator):
    return tuple(model.initial[i] for i in separator)


def assignments(domain):
    return product(*(range(lo,hi+1) for lo,hi in domain))


def exclusion(model,point,boundary_rows):
    if point.cost>model.rows[0][2]:
        return {"kind":"exclude","reason":"budget"}
    for name,a,b in boundary_rows:
        if dot(a,point.x)>b:
            return {"kind":"exclude","reason":"row","row":name}
    return None


def summary(model,separator,parts,cases,excluded,proofs,uses,local_nodes,pairs,peak,meter):
    return dict(assignments=size(model.initial),separator=[model.names[i] for i in separator],
                boundary_cases=cases,excluded_cases=excluded,composed_cases=cases-excluded,
                residual_components=len(parts),largest_residual_component=max(len(p.indexes) for p in parts),
                conditional_proofs=proofs,context_uses=uses,reused_contexts=uses-proofs,
                local_proof_nodes=local_nodes,composition_pairs=pairs,work_records=meter.work,peak_frontier=peak)


def verify_separator(raw,approval,*,trusted_sha256,cancel_event=None):
    start=time.monotonic();obj=approved(approval,trusted_sha256)
    limits=obj["limits"];deadline=Deadline(start,limits["timeout_ms"],cancel_event)
    require(type(raw) is bytes and 0<len(raw)<=limits["max_proof_bytes"],"separator_proof_limit")
    deadline.check()
    try:
        cert=_json(raw)
        require(canonical(cert)==raw,"invalid_separator_proof")
    except (CapabilityDenied,ValueError,TypeError,RecursionError):
        raise OptimizationDenied("invalid_separator_proof") from None
    require(isinstance(cert,dict) and set(cert)=={"schema","model_sha256","status","winner","separator","components","cases","summary"}
            and cert["schema"]==CERTIFICATE and cert["model_sha256"]==trusted_sha256,"invalid_separator_proof")
    model=ExactIntegerModel(obj);meter=Meter(limits,deadline)
    names=cert["separator"]
    require(isinstance(names,list) and len(names)<=MAX_SEPARATOR
            and all(isinstance(k,str) and k in model.names for k in names)
            and names==sorted(set(names)) and len(names)<len(model.names),"invalid_separator")
    separator=tuple(model.names.index(k) for k in names)
    domain=boundary_domain(model,separator)
    require(size(domain)<=MAX_BOUNDARY,"separator_domain_limit")
    parts,boundary_rows=structure(model,separator)
    records=cert["components"];cases=cert["cases"]
    require(isinstance(records,list) and len(records)==len(parts) and isinstance(cases,list)
            and len(cases)==size(domain),"invalid_separator_coverage")
    cache=[];used=[];proofs=uses=nodes=pairs=excluded=peak=0
    for part,record in zip(parts,records):
        require(isinstance(record,dict) and set(record)=={"variables","interface","contexts"}
                and record["variables"]==list(part.names) and record["interface"]==list(part.interface)
                and isinstance(record["contexts"],list) and len(record["contexts"])<=size(part.domain),"invalid_conditional_component")
        entries=[];seen=set()
        for ctx in record["contexts"]:
            deadline.check()
            require(isinstance(ctx,dict) and set(ctx)=={"values","certificate"} and isinstance(ctx["values"],list)
                    and len(ctx["values"])==len(part.domain) and all(type(v) is int and lo<=v<=hi for v,(lo,hi) in zip(ctx["values"],part.domain)),"invalid_context")
            values=tuple(ctx["values"])
            require(values not in seen,"duplicate_context")
            seen.add(values)
            points,stats=verify_local(part.condition(values),ctx["certificate"],meter)
            nodes+=stats["proof_nodes"];proofs+=1;peak=max(peak,len(points))
            entries.append((values,points))
        cache.append(entries);used.append(set())
    boundary_view=Part(model,separator,[])
    best=None
    for values,case in zip(assignments(domain),cases):
        meter.charge()
        require(isinstance(case,dict) and canonical(case.get("boundary"))==canonical(list(values)),"invalid_boundary_case")
        point=boundary_view.point(values)
        denied=exclusion(model,point,boundary_rows)
        if denied is not None:
            require(canonical(case)==canonical(dict(boundary=list(values),**denied)),"invalid_boundary_exclusion")
            excluded+=1;continue
        require(set(case)=={"boundary","kind","contexts","stages"} and case["kind"]=="compose"
                and isinstance(case["contexts"],list) and isinstance(case["stages"],list)
                and len(case["contexts"])==len(case["stages"])==len(parts),"invalid_boundary_composition")
        left=[point];ids=separator
        for i,(part,ref,stage) in enumerate(zip(parts,case["contexts"],case["stages"])):
            require(type(ref) is int and 0<=ref<len(cache[i]),"invalid_context_reference")
            key,right=cache[i][ref]
            require(key==part.project(separator,values),"context_projection_mismatch")
            used[i].add(ref);uses+=1
            left,ids,stats=verify_stage(model,left,ids,right,part,stage,meter)
            pairs+=stats["pairs"];peak=max(peak,len(left))
        require(ids==tuple(range(len(model.names))),"separator_partition_invariant")
        candidate=winner(model,left)
        if candidate is not None and (best is None or model.score(candidate)>model.score(best)):
            best=candidate
    require(all(len(s)==len(entries) for s,entries in zip(used,cache)),"unused_conditional_proof")
    status="optimal" if best is not None else "infeasible"
    witness=model.witness(best) if best is not None else None
    require(cert["status"]==status and canonical(cert["winner"])==canonical(witness),"invalid_global_winner")
    stats=summary(model,separator,parts,len(cases),excluded,proofs,uses,nodes,pairs,peak,meter)
    require(canonical(cert["summary"])==canonical(stats),"invalid_separator_summary")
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
        print(json.dumps(verify_separator(_read(a.certificate,MAX_PROOF),_read(a.approval,MAX_PLAN),trusted_sha256=a.trust_sha256),indent=2))
    except (OptimizationDenied,CapabilityDenied,ValueError,OSError) as exc:p.error(str(exc))


if __name__=="__main__":main()
