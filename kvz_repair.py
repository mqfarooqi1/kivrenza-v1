"""Incrementally repair a certified junction-tree proof, preserving verified messages."""
import argparse
import json
from pathlib import Path

from kvz_capabilities import CapabilityDenied,_read,canonical,sha256
from kvz_decompose import search_part,compose
from kvz_junction import elimination_order,union
from kvz_junction_verify import Part,leaf
from kvz_repair_verify import (CERTIFICATE,MAX_PLAN,MAX_PROOF,RepairSession,Guard,verify_junction,
    Meter,domain,assignments,fixed_values,branch_exclusion,context_key,context_dependency,
    root_dependency,wrapper_for,forest,OptimizationDenied,require)


def build_context(model,a,bag,ctx,meter):
    meter.charge()
    if not bag.children:
        _,proof,_=search_part(leaf(model,bag,ctx),meter)
        return dict(context=list(ctx),leaf=proof)
    candidates=[];branches=[];own=Part(model,(bag.variable,),[])
    for (value,) in assignments(domain(model,(bag.variable,))):
        meter.charge()
        fixed=fixed_values(bag,ctx,value);p=own.point((value,))
        denied=branch_exclusion(model,bag,fixed,p)
        if denied is not None:
            branch=dict(value=value,**denied);meter.record(branch);branches.append(branch);continue
        left=[p];ids=(bag.variable,);stages=[]
        for k in bag.children:
            child=a.bags[k];right=a.tables[k][context_key(child,fixed)]
            left,ids,stage,_=compose(model,left,ids,right,child,meter)
            stages.append(stage)
        require(ids==bag.indexes,"junction_partition_invariant")
        candidates.extend(left)
        require(len(candidates)+meter.work<=meter.limits["max_nodes"],"decomposition_node_limit")
        branches.append(dict(value=value,kind="compose",stages=stages))
        meter.record(dict(value=value,kind="compose"))
    _,merged=union(candidates,meter)
    return dict(context=list(ctx),branches=branches,union=merged)


def repair_junction(old_approval,old_raw,new_approval,*,old_trusted_sha256,trusted_sha256,cancel_event=None):
    session=RepairSession(old_approval,old_raw,new_approval,old_trusted_sha256=old_trusted_sha256,
                          trusted_sha256=trusted_sha256,cancel_event=cancel_event)
    m=session.model
    # Keep the old elimination order when the variable set and width remain
    # valid. For structural edits, derive a new order and match by names.
    order=None
    if m.names==session.old_model.names:
        try:forest(m,session.old_order);order=session.old_order
        except OptimizationDenied:pass
    if order is None:order=elimination_order(m,session.deadline)
    a=session.assembly(order);search=Meter(session.limits,session.deadline)
    records=[];roots=[]
    for v in order:
        bag=a.bags[v];a.begin(v);wrappers=[]
        for ctx in assignments(domain(m,bag.separator)):
            dep=context_dependency(m,a.bags,bag,ctx,a.messages,session.deadline)
            old=session.prior.get((m.names[v],ctx));reuse=old is not None and old[0]==dep
            entry=old[1] if reuse else build_context(m,a,bag,ctx,search)
            wrappers.append(wrapper_for(dep,old,{"context":list(ctx)},entry))
            a.add_context(v,ctx,entry,reuse,None if old is None else old[2])
        records.append(dict(variable=m.names[v],contexts=wrappers))
    for r in a.roots:
        bag=a.bags[r];right=a.tables[r][()]
        dep=root_dependency(m,bag,a.ids,a.left,right)
        old=session.prior_roots.get(m.names[r]);reuse=old is not None and old[0]==dep
        if reuse:stage=old[1]
        else:_,_,stage,_=compose(m,a.left,a.ids,right,bag,search)
        roots.append(wrapper_for(dep,old,{"root":m.names[r]},stage))
        a.add_root(r,stage,reuse)
    full=a.finish(trusted_sha256)
    require(search.work==a.repair["work_rebuilt"],"repair_count_invariant")
    raw=canonical(dict(schema=CERTIFICATE,base_model_sha256=old_trusted_sha256,base_proof_sha256=session.old_digest,
                       model_sha256=trusted_sha256,new_proof_sha256=sha256(full),order=[m.names[i] for i in order],
                       bags=records,root_stages=roots,summary=a.repair))
    require(len(raw)<=session.limits["max_proof_bytes"],"repair_proof_limit")
    verify_junction(full,new_approval,trusted_sha256=trusted_sha256,cancel_event=Guard(session.deadline))
    return raw,full


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("old_approval",type=Path);p.add_argument("old_proof",type=Path);p.add_argument("new_approval",type=Path)
    p.add_argument("--old-trust-sha256",required=True);p.add_argument("--trust-sha256",required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    try:
        raw,full=repair_junction(_read(a.old_approval,MAX_PLAN),_read(a.old_proof,MAX_PROOF),_read(a.new_approval,MAX_PLAN),
                                  old_trusted_sha256=a.old_trust_sha256,trusted_sha256=a.trust_sha256)
        with a.out.open("xb") as f:f.write(raw)
        r=json.loads(raw);new=json.loads(full)
        print(json.dumps(dict(repair_sha256=sha256(raw),new_proof_sha256=sha256(full),status=new["status"],
                              winner=new["winner"],summary=r["summary"]),indent=2))
    except (OptimizationDenied,CapabilityDenied,ValueError,OSError) as exc:p.error(str(exc))


if __name__=="__main__":main()
