"""Independent reconstruction and validation of incremental junction proof deltas."""
from fractions import Fraction
import argparse
import json
from pathlib import Path
import time

from kvz_capabilities import CapabilityDenied,_json,_read,canonical,sha256
from kvz_decompose_verify import MAX_FRONTIER,merge_layout
from kvz_junction_verify import (CERTIFICATE as JUNCTION,ExactIntegerModel,Part,approved,Deadline,Meter,
    dot,domain,assignments,forest,fixed_values,branch_exclusion,context_key,statistics,counters,
    zero,winner,verify_junction,OptimizationDenied,require,MAX_PLAN,MAX_PROOF)

CERTIFICATE="kivrenza.junction-repair/1"


def digest(obj):
    return sha256(canonical(obj))


class Guard:
    """Compose the new operation deadline with the existing verifier deadline."""
    def __init__(self,deadline):self.deadline=deadline
    def is_set(self):
        self.deadline.check()
        return False


def names(model,indexes):
    return [model.names[i] for i in indexes]


def schema(model):
    return [list(model.ids),[str(w) for w in model.weights]]


def message(model,indexes,points):
    """Exact interface identity; no untrusted cached objective totals."""
    return digest([names(model,indexes),list(model.ids),
                   [[list(p.x),[str(x) for x in p.effects],str(p.cost),str(p.expected)] for p in points]])


def points_from(model,indexes,raw,deadline):
    require(isinstance(raw,list) and len(raw)<=MAX_FRONTIER,"repair_frontier_limit")
    part=Part(model,indexes,[]);points=[]
    for x in raw:
        deadline.check()
        require(isinstance(x,list) and len(x)==len(indexes)
                and all(type(v) is int and lo<=v<=hi for v,(lo,hi) in zip(x,part.initial)),"invalid_repair_point")
        t=tuple(x)
        require(not points or points[-1].x<t,"invalid_repair_frontier_order")
        points.append(part.point(t))
    return points


def context_points(model,bag,entry,deadline):
    require(isinstance(entry,dict),"invalid_repair_context")
    obj=entry.get("union" if bag.children else "leaf")
    require(isinstance(obj,dict) and "frontier" in obj,"invalid_repair_context")
    return points_from(model,bag.indexes,obj["frontier"],deadline)


def context_dependency(model,bags,bag,ctx,messages,deadline):
    """Sufficient exact dependency identity for a single conditioned proof.

    The input contains shifted rows, the own variable's exact objective
    coefficients/domain, and the ordered semantic messages actually
    consulted by non-excluded branches. Global floors/baselines are
    deliberately NOT local dependencies. Budget binds internal merges.
    """
    deadline.check()
    v=bag.variable
    rows=[[k,str(a[v]),str(b-dot(tuple(a[i] for i in bag.separator),ctx))] for k,a,b in bag.rows]
    data=dict(variable=model.names[v],separator=names(model,bag.separator),context=list(ctx),
              subtree=names(model,bag.indexes),children=[[model.names[k],names(model,bags[k].separator)] for k in bag.children],
              domain=list(model.initial[v]),cost=str(model.costs[v]),
              effects=[str(g[v]) for g in model.gains[:-1]],scenarios=schema(model),rows=rows)
    if bag.children:
        data["budget"]=str(model.rows[0][2]);branches=[]
        own=Part(model,(v,),[])
        for (value,) in assignments(domain(model,(v,))):
            deadline.check()
            fixed=fixed_values(bag,ctx,value)
            denied=branch_exclusion(model,bag,fixed,own.point((value,)))
            if denied is not None:branches.append([value,denied])
            else:
                branches.append([value,[[model.names[k],messages[k][context_key(bags[k],fixed)]] for k in bag.children]])
        data["branches"]=branches
    return digest(data)


def root_dependency(model,bag,left_ids,left,right):
    return digest(dict(root=model.names[bag.variable],schema=schema(model),budget=str(model.rows[0][2]),
                       left=message(model,left_ids,left),right=message(model,bag.indexes,right)))


def parse_order(model,raw):
    require(isinstance(raw,list) and len(raw)==len(model.names) and all(isinstance(v,str) and v in model.names for v in raw)
            and len(set(raw))==len(raw),"invalid_repair_order")
    return tuple(model.names.index(v) for v in raw)


def entry_counts(entry,bag):
    """Logical record counts, independently checked again by verify_junction."""
    c=counters();c["contexts"]=1
    if not bag.children:
        require(isinstance(entry.get("leaf"),dict) and isinstance(entry["leaf"].get("proof"),list)
                and isinstance(entry["leaf"].get("frontier"),list),"invalid_repair_leaf")
        c["leaf_proof_nodes"]=len(entry["leaf"]["proof"]);c["peak_frontier"]=len(entry["leaf"]["frontier"])
    else:
        require(isinstance(entry.get("branches"),list) and isinstance(entry.get("union"),dict)
                and isinstance(entry["union"].get("coverage"),list) and isinstance(entry["union"].get("frontier"),list),"invalid_repair_branch")
        c["branches"]=len(entry["branches"])
        for branch in entry["branches"]:
            require(isinstance(branch,dict),"invalid_repair_branch")
            if branch.get("kind")=="exclude":c["excluded_branches"]+=1
            else:
                require(isinstance(branch.get("stages"),list),"invalid_repair_branch")
                for stage in branch["stages"]:
                    require(isinstance(stage,dict) and isinstance(stage.get("coverage"),list)
                            and isinstance(stage.get("frontier"),list),"invalid_repair_stage")
                    c["composition_pairs"]+=len(stage["coverage"])
                    c["peak_frontier"]=max(c["peak_frontier"],len(stage["frontier"]))
        c["union_candidates"]=len(entry["union"]["coverage"])
        c["peak_frontier"]=max(c["peak_frontier"],len(entry["union"]["frontier"]))
    return c


def work(c):
    return sum(c[k] for k in ("contexts","leaf_proof_nodes","branches","composition_pairs","union_candidates"))


class Assembly:
    def __init__(self,model,order,limits,deadline):
        self.model=model;self.order=order;self.bags,self.roots=forest(model,order)
        self.deadline=deadline;self.meter=Meter(limits,deadline);self.stats=counters()
        self.tables={};self.messages={};self.entries={};self.roots_out=[]
        self.repair=dict(contexts_reused=0,contexts_rebuilt=0,root_stages_reused=0,root_stages_rebuilt=0,
                         work_reused=0,work_rebuilt=0,rebuilt_contexts_same_interface=0)
        self.left=[zero(model)];self.ids=()

    def begin(self,v):
        self.tables[v]={};self.messages[v]={};self.entries[v]=[]

    def add_context(self,v,ctx,entry,reuse,previous=None):
        require(isinstance(entry,dict) and canonical(entry.get("context"))==canonical(list(ctx)),"invalid_repair_context")
        bag=self.bags[v]
        c=entry_counts(entry,bag);n=work(c)
        self.meter.charge(n);self.meter.record(entry)
        for k in c:
            if k=="peak_frontier":self.stats[k]=max(self.stats[k],c[k])
            else:self.stats[k]+=c[k]
        points=context_points(self.model,bag,entry,self.deadline)
        d=message(self.model,bag.indexes,points)
        self.tables[v][ctx]=points;self.messages[v][ctx]=d;self.entries[v].append(entry)
        self.repair["contexts_reused" if reuse else "contexts_rebuilt"]+=1
        self.repair["work_reused" if reuse else "work_rebuilt"]+=n
        if not reuse and previous is not None and previous==d:self.repair["rebuilt_contexts_same_interface"]+=1

    def add_root(self,r,stage,reuse):
        require(isinstance(stage,dict) and isinstance(stage.get("coverage"),list) and isinstance(stage.get("frontier"),list),"invalid_repair_root")
        n=len(stage["coverage"])
        self.meter.charge(n);self.meter.record(stage)
        self.ids,_=merge_layout(self.ids,self.bags[r].indexes)
        self.left=points_from(self.model,self.ids,stage["frontier"],self.deadline)
        self.roots_out.append(stage)
        self.stats["composition_pairs"]+=n;self.stats["peak_frontier"]=max(self.stats["peak_frontier"],len(self.left))
        self.repair["root_stages_reused" if reuse else "root_stages_rebuilt"]+=1
        self.repair["work_reused" if reuse else "work_rebuilt"]+=n

    def finish(self,trust):
        require(self.ids==tuple(range(len(self.model.names))),"repair_partition_invariant")
        best=winner(self.model,self.left)
        recs=[dict(variable=self.model.names[v],separator=names(self.model,self.bags[v].separator),
                   children=names(self.model,self.bags[v].children),contexts=self.entries[v]) for v in self.order]
        proof=canonical(dict(schema=JUNCTION,model_sha256=trust,status="optimal" if best is not None else "infeasible",
                             winner=self.model.witness(best) if best is not None else None,order=names(self.model,self.order),
                             bags=recs,root_stages=self.roots_out,
                             summary=statistics(self.model,self.bags,self.roots,self.stats,self.meter)))
        require(len(proof)<=self.meter.limits["max_proof_bytes"],"junction_proof_limit")
        self.repair["full_work_records"]=self.meter.work
        require(self.repair["work_reused"]+self.repair["work_rebuilt"]==self.meter.work,"repair_count_invariant")
        self.deadline.check()
        return proof


class RepairSession:
    def __init__(self,old_approval,old_raw,new_approval,*,old_trusted_sha256,trusted_sha256,cancel_event=None):
        start=time.monotonic();new_obj=approved(new_approval,trusted_sha256)
        self.limits=new_obj["limits"];self.deadline=Deadline(start,self.limits["timeout_ms"],cancel_event)
        self.deadline.check()
        self.model=ExactIntegerModel(new_obj);self.old_model=ExactIntegerModel(approved(old_approval,old_trusted_sha256))
        # Validate the full base proof before trusting any cached entry.
        verify_junction(old_raw,old_approval,trusted_sha256=old_trusted_sha256,cancel_event=Guard(self.deadline))
        self.old=_json(old_raw);self.old_order=parse_order(self.old_model,self.old["order"])
        old_bags,old_roots=forest(self.old_model,self.old_order)
        tables={};messages={};self.prior={};self.prior_roots={}
        for v,record in zip(self.old_order,self.old["bags"]):
            bag=old_bags[v];tables[v]={};messages[v]={}
            for ctx,entry in zip(assignments(domain(self.old_model,bag.separator)),record["contexts"]):
                dep=context_dependency(self.old_model,old_bags,bag,ctx,messages,self.deadline)
                points=context_points(self.old_model,bag,entry,self.deadline)
                out=message(self.old_model,bag.indexes,points)
                self.prior[(self.old_model.names[v],ctx)]=(dep,entry,out)
                tables[v][ctx]=points;messages[v][ctx]=out
        left=[zero(self.old_model)];ids=()
        for r,stage in zip(old_roots,self.old["root_stages"]):
            bag=old_bags[r];right=tables[r][()]
            dep=root_dependency(self.old_model,bag,ids,left,right)
            self.prior_roots[self.old_model.names[r]]=(dep,stage)
            ids,_=merge_layout(ids,bag.indexes)
            left=points_from(self.old_model,ids,stage["frontier"],self.deadline)
        self.old_digest=sha256(old_raw);self.old_trust=old_trusted_sha256;self.trust=trusted_sha256

    def assembly(self,order):
        return Assembly(self.model,order,self.limits,self.deadline)


def action(wrapper,dep,previous,identity):
    require(isinstance(wrapper,dict) and all(wrapper.get(k)==v for k,v in identity.items())
            and wrapper.get("dependency_sha256")==dep,"repair_dependency_mismatch")
    kind=wrapper.get("kind")
    if kind=="reuse":
        require(set(wrapper)==set(identity)|{"kind","dependency_sha256","source_sha256"}
                and previous is not None and previous[0]==dep and wrapper["source_sha256"]==digest(previous[1]),"invalid_proof_reuse")
        return previous[1],True
    require(kind=="replace" and set(wrapper)==set(identity)|{"kind","dependency_sha256","entry"},"invalid_repair_action")
    return wrapper["entry"],False


def wrapper_for(dep,previous,identity,entry=None):
    if previous is not None and previous[0]==dep:
        return dict(**identity,kind="reuse",dependency_sha256=dep,source_sha256=digest(previous[1]))
    return dict(**identity,kind="replace",dependency_sha256=dep,entry=entry)


def verify_repair(raw,old_approval,old_raw,new_approval,*,old_trusted_sha256,trusted_sha256,cancel_event=None):
    """Return an independently checked ordinary v0.76 proof reconstructed from a delta."""
    session=RepairSession(old_approval,old_raw,new_approval,old_trusted_sha256=old_trusted_sha256,
                          trusted_sha256=trusted_sha256,cancel_event=cancel_event)
    require(type(raw) is bytes and 0<len(raw)<=session.limits["max_proof_bytes"],"repair_proof_limit")
    try:
        cert=_json(raw);require(canonical(cert)==raw,"invalid_repair_proof")
        require(isinstance(cert,dict) and set(cert)=={"schema","base_model_sha256","base_proof_sha256","model_sha256","new_proof_sha256","order","bags","root_stages","summary"}
                and cert["schema"]==CERTIFICATE and cert["base_model_sha256"]==old_trusted_sha256
                and cert["base_proof_sha256"]==session.old_digest and cert["model_sha256"]==trusted_sha256,"repair_base_mismatch")
        a=session.assembly(parse_order(session.model,cert["order"]))
        require(isinstance(cert["bags"],list) and len(cert["bags"])==len(a.order),"invalid_repair_bags")
        m=session.model
        for v,record in zip(a.order,cert["bags"]):
            bag=a.bags[v];a.begin(v)
            require(isinstance(record,dict) and set(record)=={"variable","contexts"} and record["variable"]==m.names[v]
                    and isinstance(record["contexts"],list),"invalid_repair_bag")
            expected=list(assignments(domain(m,bag.separator)))
            require(len(record["contexts"])==len(expected),"invalid_repair_context_count")
            for ctx,wrapper in zip(expected,record["contexts"]):
                require(isinstance(wrapper,dict) and canonical(wrapper.get("context"))==canonical(list(ctx)),"invalid_repair_context")
                dep=context_dependency(m,a.bags,bag,ctx,a.messages,session.deadline)
                old=session.prior.get((m.names[v],ctx))
                entry,reuse=action(wrapper,dep,old,{"context":list(ctx)})
                a.add_context(v,ctx,entry,reuse,None if old is None else old[2])
        require(isinstance(cert["root_stages"],list) and len(cert["root_stages"])==len(a.roots),"invalid_repair_roots")
        for r,wrapper in zip(a.roots,cert["root_stages"]):
            dep=root_dependency(m,a.bags[r],a.ids,a.left,a.tables[r][()])
            old=session.prior_roots.get(m.names[r])
            stage,reuse=action(wrapper,dep,old,{"root":m.names[r]})
            a.add_root(r,stage,reuse)
        full=a.finish(trusted_sha256)
        require(sha256(full)==cert["new_proof_sha256"] and canonical(a.repair)==canonical(cert["summary"]),"invalid_repair_summary")
        # Never accept dependency fingerprints alone: independently check
        # the entire ordinary certificate against the new approved model.
        verified=verify_junction(full,new_approval,trusted_sha256=trusted_sha256,cancel_event=Guard(session.deadline))
        return full,dict(verified=True,repair_sha256=sha256(raw),new_proof_sha256=sha256(full),
                         status=verified["status"],winner=verified["winner"],summary=a.repair,junction_summary=verified["summary"])
    except (CapabilityDenied,ValueError,TypeError,KeyError,IndexError,RecursionError) as exc:
        raise OptimizationDenied("invalid_repair_proof") from None


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("old_approval",type=Path);p.add_argument("old_proof",type=Path)
    p.add_argument("new_approval",type=Path);p.add_argument("repair",type=Path)
    p.add_argument("--old-trust-sha256",required=True);p.add_argument("--trust-sha256",required=True)
    p.add_argument("--out-proof",type=Path)
    a=p.parse_args()
    try:
        full,result=verify_repair(_read(a.repair,MAX_PROOF),_read(a.old_approval,MAX_PLAN),_read(a.old_proof,MAX_PROOF),
                                  _read(a.new_approval,MAX_PLAN),old_trusted_sha256=a.old_trust_sha256,trusted_sha256=a.trust_sha256)
        if a.out_proof is not None:
            with a.out_proof.open("xb") as f:f.write(full)
        print(json.dumps(result,indent=2))
    except (OptimizationDenied,CapabilityDenied,ValueError,OSError) as exc:p.error(str(exc))


if __name__=="__main__":main()
