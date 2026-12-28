"""Independently reconstructed change certificates for approved workflow pairs."""
import argparse
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
import json
import time

from kvz_capabilities import CapabilityDenied, _bindings, _read, canonical, sha256
from kvz_workflow import (_assets, _Deadline, _Stop, MAX_PLAN, MAX_PACKAGE,
                          WorkflowDenied, verify_workflow)

SCHEMA="kivrenza.certified-revision/1"
MAX_CERTIFICATE=8*1024*1024
MAX_PATCHES=8192
_MISSING=object()
_BASE_QUERY=("group","field","target","reference","operator")


class RevisionDenied(Exception):
    """Stable reason with optional before/after side and failing stage."""
    def __init__(self,code,side=None,stage=None):
        self.code,self.side,self.stage=code,side,stage
        super().__init__(":".join(v for v in (side,stage,code) if v is not None))


@dataclass(frozen=True)
class Revision:
    plan: bytes
    assets: dict
    package: bytes
    trusted_sha256: str


def _require(ok,code):
    if not ok:
        raise RevisionDenied(code)


def _verified(revision,side,deadline):
    """Reconstruct the exact certified package without trusting claimed results."""
    _require(type(revision) is Revision,"invalid_revision")
    deadline.check()
    try:
        assets=_assets(revision.assets)
        checked=verify_workflow(revision.package,revision.plan,assets,
                        trusted_sha256=revision.trusted_sha256,cancel_event=deadline)
    except WorkflowDenied as exc:
        deadline.check()
        raise RevisionDenied(exc.code,side,exc.stage) from None
    deadline.check()
    return json.loads(revision.plan),json.loads(revision.package),checked


def _escape(key):
    return key.replace("~","~0").replace("/","~1")


class _PatchBudget:
    def __init__(self,deadline):
        self.deadline=deadline
        self.entries=0
        self.bytes=0
    def add(self,patch):
        self.deadline.check()
        self.entries+=1
        self.bytes+=len(canonical(patch))
        _require(self.entries<=MAX_PATCHES and self.bytes<=MAX_CERTIFICATE,
                 "revision_patch_limit")


def _patch(before,after,budget,path=""):
    """Deterministic JSON Pointer differences, distinguishing missing/null/bool/int.

    Arrays are atomic because order is meaningful (e.g. handoff segments).
    Each change carries exact old/new values; it is not an executable JSON Patch.
    """
    budget.deadline.check()
    if type(before) is dict and type(after) is dict:
        out=[]
        for key in sorted(set(before)|set(after)):
            out.extend(_patch(before.get(key,_MISSING),after.get(key,_MISSING),budget,
                              path+"/"+_escape(key)))
        return out
    if before is not _MISSING and after is not _MISSING and canonical(before)==canonical(after):
        return []
    if before is _MISSING:
        item=dict(path=path,op="added",after=after)
    elif after is _MISSING:
        item=dict(path=path,op="removed",before=before)
    else:
        item=dict(path=path,op="replaced",before=before,after=after)
    budget.add(item)
    return [item]


def _sections(stage,record):
    claim=record["claim"]
    binding=record["input"]
    return dict(program=dict(asset=stage["program"],sha256=claim["program_sha256"]),
                recipe=stage["input"],input={k:binding[k] for k in ("alias","bytes","sha256")},
                lineage=binding["origin"],contract=stage["contract"],query=claim["comparison"],
                result=claim["result"],checks={k:record[k] for k in ("preconditions","postconditions")})


def _fingerprints(sections,record):
    return dict(claim_sha256=sha256(canonical(record["claim"])),
                **{k+"_sha256":sha256(canonical(v)) for k,v in sorted(sections.items())})


def _parents(sections):
    if sections is None:return {}
    # A stage may contribute multiple segments, but its exact claim is one
    # identity. The full ordered segment list is retained in the lineage diff.
    return {x["stage"]:x["claim_sha256"] for x in sections["lineage"].get("sources",[])}


def _comparison(before,after,deadline):
    if before is None or after is None:
        return dict(comparable=False,reason="stage_added" if before is None else "stage_removed")
    q,r=before["query"],after["query"]
    changed=[k for k in _BASE_QUERY if q[k]!=r[k]]
    if changed:
        return dict(comparable=False,reason="query_identity_changed",changed_fields=changed)
    a,b=before["result"],after["result"]
    aa,bb=a["answers"],b["answers"]
    shared=sorted(aa.keys() & bb.keys())
    measure_changes=[]
    holds_changed=[]
    values_changed=[]
    same_trial=q["trial"]==r["trial"] and q["trial"] is not None
    for measure in shared:
        deadline.check()
        old,new=aa[measure],bb[measure]
        values={}
        for group in sorted(old["values"]):
            x,y=old["values"][group],new["values"][group]
            values[group]=dict(before=x,after=y,delta=str(Fraction(y)-Fraction(x)))
        if old["holds"]!=new["holds"]:holds_changed.append(measure)
        if any(v["delta"]!="0" for v in values.values()):values_changed.append(measure)
        record=dict(measure=measure,holds_before=old["holds"],holds_after=new["holds"],
                    values=values)
        if same_trial:
            x,y=old["minimum"],new["minimum"]
            record["trial_minimum"]=dict(before=x,after=y,
                    delta=y-x if type(x) is int and type(y) is int else None)
        measure_changes.append(record)
    counts={k:dict(before=a["counts"][k],after=b["counts"][k],
                    delta=b["counts"][k]-a["counts"][k]) for k in sorted(a["counts"])}
    return dict(comparable=True,counts=counts,measures=measure_changes,
                added_measures=sorted(bb.keys()-aa.keys()),removed_measures=sorted(aa.keys()-bb.keys()),
                holds_changed=holds_changed,values_changed=values_changed,
                disagreement_before=a["disagreement"],disagreement_after=b["disagreement"],
                trial_comparable=same_trial)


def _stage(sid,old,new,old_record,new_record,budget):
    deadline=budget.deadline
    left=_sections(old,old_record) if old is not None else None
    right=_sections(new,new_record) if new is not None else None
    diffs={}
    for k in sorted(set(left or {})|set(right or {})):
        changes=_patch((left or {}).get(k,_MISSING),(right or {}).get(k,_MISSING),budget)
        if changes:diffs[k]=changes
    parents=[]
    a,b=_parents(left),_parents(right)
    for parent in sorted(a.keys()|b.keys()):
        parents.append(dict(stage=parent,before=a.get(parent),after=b.get(parent),
                    changed=a.get(parent)!=b.get(parent)))
    if left is not None and right is not None:
        evaluation_changes=[]
        if left["program"]["sha256"]!=right["program"]["sha256"]:evaluation_changes.append("program")
        if canonical(left["input"])!=canonical(right["input"]):evaluation_changes.append("input")
        if canonical(left["contract"])!=canonical(right["contract"]):evaluation_changes.append("contract")
        reuse_eligible=not evaluation_changes
        presence="retained"
    else:
        presence="added" if left is None else "removed"
        evaluation_changes=["new_stage" if presence=="added" else "removed_stage"]
        reuse_eligible=False
    return dict(id=sid,presence=presence,
                before=_fingerprints(left,old_record) if left is not None else None,
                after=_fingerprints(right,new_record) if right is not None else None,
                changes=diffs,parents=parents,evaluation_changes=evaluation_changes,
                reuse_eligible=reuse_eligible,comparison=_comparison(left,right,deadline))


def _construct(before,after,deadline):
    lp,lr,lh=_verified(before,"before",deadline)
    rp,rr,rh=_verified(after,"after",deadline)
    budget=_PatchBudget(deadline)
    left={s["id"]:s for s in lp["stages"]}
    right={s["id"]:s for s in rp["stages"]}
    lrec={s["id"]:s for s in lr["stages"]}
    rrec={s["id"]:s for s in rr["stages"]}
    assets=_patch({v["alias"]:v for v in lp["assets"]},
                  {v["alias"]:v for v in rp["assets"]},budget)
    limits=_patch(lp["limits"],rp["limits"],budget)
    records=[]
    for sid in sorted(left.keys()|right.keys()):
        deadline.check()
        records.append(_stage(sid,left.get(sid),right.get(sid),lrec.get(sid),rrec.get(sid),budget))
    raw=canonical(dict(schema=SCHEMA,
        before={k:lh[k] for k in ("workflow_sha256","package_sha256")},
        after={k:rh[k] for k in ("workflow_sha256","package_sha256")},
        assets=assets,workflow_limits=limits,stages=records))
    _require(len(raw)<=MAX_CERTIFICATE,"revision_certificate_limit")
    deadline.check()
    return raw


def certify_revision(before,after,*,timeout_ms=600000,cancel_event=None):
    """Independently certify two exact packages and derive deterministic changes.

    The result attests observed differences, not a causal counterfactual or
    actual cache usage. Neither the interpreter nor the cache is consulted.
    """
    _require(type(timeout_ms) is int and 1<=timeout_ms<=600000,"invalid_revision_timeout")
    deadline=_Deadline(time.monotonic(),timeout_ms,cancel_event)
    try:
        return _construct(before,after,deadline)
    except _Stop as exc:
        # Translate the shared cooperative deadline to the revision boundary.
        raise RevisionDenied("revision_deadline" if str(exc)=="workflow_deadline" else str(exc)) from None


def verify_revision(certificate,before,after,*,timeout_ms=600000,cancel_event=None):
    """Reject any changed, noncanonical, reordered, incomplete or forged certificate."""
    _require(type(certificate) is bytes and 0<len(certificate)<=MAX_CERTIFICATE,
             "revision_certificate_limit")
    expected=certify_revision(before,after,timeout_ms=timeout_ms,cancel_event=cancel_event)
    _require(certificate==expected,"revision_certificate_mismatch")
    return dict(verified=True,certificate_sha256=sha256(expected),
                stages=len(json.loads(expected)["stages"]))


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    sub=ap.add_subparsers(dest="command",required=True)
    for command in ("certify","verify"):
        p=sub.add_parser(command)
        for side in ("before","after"):
            p.add_argument("--"+side+"-plan",type=Path,required=True)
            p.add_argument("--"+side+"-package",type=Path,required=True)
            p.add_argument("--"+side+"-bind",action="append",default=[],metavar="ALIAS=FILE")
            p.add_argument("--"+side+"-trust-sha256",required=True)
        p.add_argument("--timeout-ms",type=int,default=600000)
        if command=="certify":p.add_argument("--out",type=Path,required=True)
        else:p.add_argument("certificate",type=Path)
    args=ap.parse_args()
    try:
        def revision(side):
            return Revision(_read(getattr(args,side+"_plan"),MAX_PLAN),
                     _bindings(getattr(args,side+"_bind")),
                     _read(getattr(args,side+"_package"),MAX_PACKAGE),
                     getattr(args,side+"_trust_sha256"))
        before,after=revision("before"),revision("after")
        if args.command=="certify":
            raw=certify_revision(before,after,timeout_ms=args.timeout_ms)
            with args.out.open("xb") as f:f.write(raw)
            print(json.dumps(dict(certificate_sha256=sha256(raw),stages=len(json.loads(raw)["stages"])),indent=2))
        else:
            print(json.dumps(verify_revision(_read(args.certificate,MAX_CERTIFICATE),before,after,
                                             timeout_ms=args.timeout_ms),indent=2))
    except (RevisionDenied,CapabilityDenied,ValueError,OSError) as exc:
        ap.error(str(exc))


if __name__=="__main__":
    main()
