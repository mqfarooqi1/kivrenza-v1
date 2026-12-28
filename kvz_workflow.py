"""Certified comparison workflows: approved DAGs and independently replayed handoffs."""
import argparse
import csv
from fractions import Fraction
import heapq
import io
import json
from pathlib import Path
import re
import time
import threading

import kivrenza_comparison_verify as comparison
from kvz_capabilities import (CapabilityDenied, _snapshot, _kind, _bindings,
    _read, _json, canonical, sha256, grant, MAX_CSV)
from kvz_execution_contract import (ContractDenied,_normalise,_pointer,_at,
    check_preconditions,check_postconditions,seal_contract,run_contract)

PLAN="kivrenza.workflow-plan/1"
PACKAGE="kivrenza.certified-workflow/1"
MAX_PLAN=128*1024
MAX_PACKAGE=8*1024*1024
MAX_STAGES=16
MAX_SEGMENTS=32
MAX_ROWS=100000
MAX_COLUMNS=32
MAX_CELL=4096
IDENTIFIER=re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,63}")
COLUMN=re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")


class WorkflowDenied(Exception):
    def __init__(self,code,stage=None):
        self.code,self.stage=code,stage
        super().__init__(code)


class _Stop(Exception):
    pass


def require(ok,code="invalid_workflow",stage=None):
    if not ok:
        raise WorkflowDenied(code,stage)


def _id(x):
    return isinstance(x,str) and IDENTIFIER.fullmatch(x) is not None


def _column(x):
    return isinstance(x,str) and COLUMN.fullmatch(x) is not None


def _graph(stages):
    """Derive edges exclusively from actual source segments, then order them."""
    ids={s["id"] for s in stages}
    deps={}
    for s in stages:
        input_spec=s["input"]
        parents={seg["stage"] for seg in input_spec.get("segments",[])}
        require(parents<=ids and s["id"] not in parents,"invalid_dependency",s["id"])
        deps[s["id"]]=parents
    ready=[k for k,v in deps.items() if not v]
    heapq.heapify(ready)
    order=[]
    while ready:
        stage=heapq.heappop(ready)
        order.append(stage)
        for target in sorted(deps):
            if stage in deps[target]:
                deps[target].remove(stage)
                if not deps[target]: heapq.heappush(ready,target)
    require(len(order)==len(stages),"workflow_cycle")
    return order


def _assets(assets):
    try:
        return _snapshot(b"workflow",assets)
    except CapabilityDenied as exc:
        raise WorkflowDenied(exc.code) from None


def _normalise_plan(spec,assets):
    require(isinstance(spec,dict) and set(spec)=={"limits","stages"})
    caps=spec["limits"]
    require(isinstance(caps,dict) and set(caps)=={"timeout_ms","max_package_bytes"}
            and type(caps["timeout_ms"]) is int and 1<=caps["timeout_ms"]<=600000
            and type(caps["max_package_bytes"]) is int and 1<=caps["max_package_bytes"]<=MAX_PACKAGE,
            "invalid_workflow_limits")
    stages=spec["stages"]
    require(isinstance(stages,list) and 1<=len(stages)<=MAX_STAGES,"stage_limit")
    used,ids,result=set(),set(),[]
    for s in stages:
        require(isinstance(s,dict) and set(s)=={"id","program","input","contract"}
                and _id(s["id"]) and s["id"] not in ids,"invalid_stage")
        sid=s["id"];ids.add(sid)
        name=s["program"]
        require(isinstance(name,str) and name in assets and name.lower().endswith(".kvz"),
                "missing_program",sid)
        used.add(name)
        try:
            filename,_=comparison.parse_program(assets[name])
            require(_kind(filename)=="read_csv","comparison_input_mismatch",sid)
        except (ValueError,UnicodeError,RecursionError,CapabilityDenied):
            raise WorkflowDenied("unsupported_certified_program",sid) from None
        inp=s["input"]
        require(isinstance(inp,dict) and inp.get("alias")==filename,"comparison_input_mismatch",sid)
        if set(inp)=={"alias","asset"}:
            asset=inp["asset"]
            require(isinstance(asset,str) and asset in assets and asset.lower().endswith(".csv"),
                    "missing_csv_asset",sid)
            used.add(asset)
        else:
            require(set(inp)=={"alias","columns","segments"},"invalid_handoff",sid)
            columns,segments=inp["columns"],inp["segments"]
            require(isinstance(columns,list) and 1<=len(columns)<=MAX_COLUMNS
                    and all(_column(x) for x in columns) and len(columns)==len(set(columns)),
                    "invalid_handoff_columns",sid)
            require(isinstance(segments,list) and 1<=len(segments)<=MAX_SEGMENTS,
                    "invalid_handoff_segments",sid)
            for seg in segments:
                require(isinstance(seg,dict) and set(seg)=={"stage","path","fields"}
                        and _id(seg["stage"]),"invalid_handoff_segment",sid)
                try:
                    _pointer(seg["path"])
                except ContractDenied:
                    raise WorkflowDenied("invalid_handoff_path",sid) from None
                fields=seg["fields"]
                require(isinstance(fields,list) and len(fields)==len(columns),"invalid_handoff_fields",sid)
                for field in fields:
                    require(isinstance(field,dict) and len(field)==1,"invalid_handoff_field",sid)
                    if "path" in field:
                        try:_pointer(field["path"])
                        except ContractDenied:raise WorkflowDenied("invalid_handoff_path",sid) from None
                    elif "key" in field:
                        require(field["key"] is True,"invalid_handoff_key",sid)
                    else:
                        require("literal" in field and isinstance(field["literal"],str)
                                and len(field["literal"])<=MAX_CELL,"invalid_handoff_literal",sid)
        try:
            # Validate contract syntax and rule authority without reading data.
            # Its ensures refer to the independent claim payload, not engine internals.
            contract=_normalise(s["contract"],{"inputs":[{"alias":filename,"operation":"read_csv"}]})
        except ContractDenied as exc:
            raise WorkflowDenied(exc.code,sid) from None
        result.append(dict(id=sid,program=name,input=inp,contract=contract))
    require(used==set(assets),"unused_workflow_asset")
    _graph(result)
    return dict(limits=caps,stages=sorted(result,key=lambda s:s["id"]))


def seal_workflow(spec,assets):
    assets=_assets(assets)
    obj=_normalise_plan(spec,assets)
    raw=canonical(dict(schema=PLAN,assets=[dict(alias=k,bytes=len(v),sha256=sha256(v))
                                          for k,v in sorted(assets.items())],**obj))
    require(len(raw)<=MAX_PLAN,"workflow_plan_limit")
    return raw


def approved_workflow(plan,assets,trusted_sha256):
    require(type(plan) is bytes and 0<len(plan)<=MAX_PLAN,"workflow_plan_limit")
    require(isinstance(trusted_sha256,str) and sha256(plan)==trusted_sha256,"workflow_approval_mismatch")
    try:
        obj=_json(plan)
        require(isinstance(obj,dict) and set(obj)=={"schema","assets","limits","stages"}
                and obj["schema"]==PLAN,"invalid_workflow_plan")
        exact_assets=[dict(alias=k,bytes=len(v),sha256=sha256(v)) for k,v in sorted(assets.items())]
        require(obj["assets"]==exact_assets,"workflow_asset_or_plan_mismatch")
        require(plan==seal_workflow({k:obj[k] for k in ("limits","stages")},assets),
                "workflow_asset_or_plan_mismatch")
        return obj
    except (CapabilityDenied,ValueError,TypeError,RecursionError) as exc:
        raise WorkflowDenied("invalid_workflow_plan") from exc


def _scalar(value,sid):
    # No floating point conversion, implicit rounding or boolean coercion.
    if type(value) is int:
        require(value.bit_length()<=2048,"handoff_cell_limit",sid)
        value=str(value)
    require(isinstance(value,str) and len(value)<=MAX_CELL,"handoff_not_exact_scalar",sid)
    return value


def _materialise(stage,assets,claims,stop):
    inp=stage["input"];sid=stage["id"]
    if "asset" in inp:
        raw=assets[inp["asset"]]
        origin=dict(asset=inp["asset"])
    else:
        output=io.StringIO(newline="")
        writer=csv.writer(output,lineterminator="\r\n")
        writer.writerow(inp["columns"])
        n=0
        # Bound bytes while streaming rows; conservative byte count includes
        # CSV escaping and UTF-8, not just character counts.
        pieces=[output.getvalue().encode("utf-8")]
        total=len(pieces[0])
        sources=[]
        for seg in inp["segments"]:
            stop()
            parent=claims[seg["stage"]]
            try:
                selected=_at(parent,seg["path"])
            except ContractDenied:
                raise WorkflowDenied("handoff_path_missing",sid) from None
            require(type(selected) in (dict,list),"handoff_requires_collection",sid)
            items=sorted(selected.items()) if isinstance(selected,dict) else enumerate(selected)
            sources.append(dict(stage=seg["stage"],claim_sha256=sha256(canonical(parent))))
            for key,row in items:
                if n%128==0:stop()
                require(n<MAX_ROWS,"handoff_row_limit",sid);n+=1
                cells=[]
                for field in seg["fields"]:
                    try:
                        value=key if "key" in field else field["literal"] if "literal" in field else _at(row,field["path"])
                    except ContractDenied:
                        raise WorkflowDenied("handoff_path_missing",sid) from None
                    cells.append(_scalar(value,sid))
                output.seek(0);output.truncate(0)
                writer.writerow(cells)
                piece=output.getvalue().encode("utf-8")
                total+=len(piece)
                require(total<=MAX_CSV,"handoff_byte_limit",sid)
                pieces.append(piece)
        raw=b"".join(pieces)
        origin=dict(sources=sources)
    return raw,dict(alias=inp["alias"],bytes=len(raw),sha256=sha256(raw),origin=origin)


def _projection(report,expected):
    """Project only fields the separate comparison verifier independently checks."""
    spec=expected["comparison"]
    settings={k:report[k] for k in ("group","field","target","reference","operator")}
    require(set(report["answers"])==set(spec["measures"]),"engine_claim_mismatch")
    settings["measures"]=spec["measures"]
    trial=report["trial"]
    settings["trial"]=None if trial is None else dict(limit=trial["limit"],value=str(Fraction(trial["value"])))
    answers={}
    for stat in spec["measures"]:
        item=report["answers"][stat]
        result={k:item[k] for k in ("holds","values")}
        if trial is not None:
            result["minimum"]=item["minimum"]
            if item["minimum"]:
                result.update({k:item[k] for k in ("previous","current","outcome")})
        answers[stat]=result
    return dict(format=comparison.FORMAT,program_sha256=report["program_sha256"],
                csv_sha256=report["csv_sha256"],comparison=settings,
                result=dict(counts=report["counts"],answers=answers,disagreement=report["disagreement"]))


class _Deadline:
    def __init__(self,start,timeout,cancel):
        self.end=start+timeout/1000
        self.cancel=cancel
    def reason(self):
        return ("cancelled" if self.cancel is not None and self.cancel.is_set()
                else "workflow_deadline" if time.monotonic()>=self.end else None)
    def is_set(self):
        return self.reason() is not None
    def check(self):
        reason=self.reason()
        if reason: raise _Stop(reason)


def _certify(obj,assets,h,deadline,execute,revision=None):
    """Exactly the same deterministic package on execution and independent replay."""
    stages={s["id"]:s for s in obj["stages"]}
    claims={};records=[]
    for sid in _graph(obj["stages"]):
        deadline.check()
        stage=stages[sid];source=assets[stage["program"]]
        try:
            raw,binding=_materialise(stage,assets,claims,deadline.check)
            files={binding["alias"]:raw}
            contract=stage["contract"]
            cached=revision.lookup(sid,source,binding,contract) if revision is not None else None
            if cached is None:
                pre=check_preconditions(contract,files,deadline.check)
                # The independent computation is used for all downstream handoffs.
                expected=comparison.recompute(source,raw,check=deadline.check)
                deadline.check()
                post=check_postconditions(contract,expected)
                if execute:
                    manifest=grant(source,files)
                    # Ordinary report release is internal; claim-specific postconditions
                    # are enforced on the verified payload, outside the engine.
                    engine_contract=seal_contract(manifest,dict(contract,ensures=[]))
                    out=run_contract(source,files,manifest,engine_contract,
                                     trusted_sha256=sha256(engine_contract),cancel_event=deadline)
                    deadline.check()
                    if out["status"]!="completed":
                        if out["status"]=="interrupted":
                            raise _Stop("stage_"+out["reason"])
                        raise WorkflowDenied("stage_"+out.get("denial",out["reason"]),sid)
                    require(canonical(_projection(out["report"],expected))==canonical(expected),
                            "engine_claim_mismatch",sid)
                payload=dict(claim=expected,preconditions=pre,postconditions=post)
            else:
                payload=cached
                expected=payload["claim"]
            deadline.check()
            record=dict(id=sid,input=binding,**payload)
            if revision is not None:
                revision.remember(sid,payload)
            claims[sid]=expected
            records.append(record)
            package=canonical(dict(schema=PACKAGE,workflow_sha256=h,stages=records))
            require(len(package)<=obj["limits"]["max_package_bytes"],"workflow_package_limit",sid)
        except WorkflowDenied as exc:
            raise WorkflowDenied(exc.code,exc.stage or sid) from None
        except ContractDenied as exc:
            raise WorkflowDenied("contract_"+exc.code,sid) from None
        except CapabilityDenied as exc:
            raise WorkflowDenied("capability_"+exc.code,sid) from None
        except (ValueError,KeyError,TypeError,UnicodeError,ArithmeticError,csv.Error,RecursionError):
            raise WorkflowDenied("comparison_or_projection_failed",sid) from None
    deadline.check()
    return package


def run_workflow(plan,assets,*,trusted_sha256,cancel_event=None):
    start=time.monotonic()
    assets=_assets(assets)
    obj=approved_workflow(plan,assets,trusted_sha256)
    deadline=_Deadline(start,obj["limits"]["timeout_ms"],cancel_event)
    def finish(out):
        out["elapsed_ms"]=round((time.monotonic()-start)*1000,3)
        return out
    try:
        raw=_certify(obj,assets,trusted_sha256,deadline,True)
        return finish(dict(status="completed",reason="certified",package=raw,
                           package_sha256=sha256(raw),stages=len(obj["stages"])))
    except _Stop as exc:
        return finish(dict(status="interrupted",reason=str(exc)))
    except WorkflowDenied as exc:
        return finish(dict(status="rejected",reason=exc.code,stage=exc.stage))



class _Revision:
    """Private transaction over one previous complete generation."""
    def __init__(self,previous):
        self.previous=previous
        self.entries={}
        self.decisions=[]
        self.keys={}

    def lookup(self,sid,source,binding,contract):
        # A stage identity scopes reuse; within that scope the exact program,
        # materialised CSV and full normalised contract define eligibility.
        # Lineage is deliberately not cached: fresh binding is always emitted.
        key=(sha256(source), (binding["alias"],binding["bytes"],binding["sha256"]),
             sha256(canonical(contract)))
        self.keys[sid]=key
        prior=self.previous.get(sid)
        changes=(["new_stage"] if prior is None else
                 [name for name,old,new in zip(("program","input","contract"),prior[0],key)
                  if old!=new])
        self.decisions.append(dict(stage=sid,action="computed" if changes else "reused",
                                   changes=changes))
        if not changes:
            # Never return an object shared with the authoritative cache.
            return json.loads(prior[1])
        return None

    def remember(self,sid,payload):
        self.entries[sid]=(self.keys[sid],canonical(payload))


class IncrementalWorkflow:
    """In-process, last-successful-generation cache for certified workflows.

    The host must independently approve every revision. This session accepts
    no externally supplied cache entries, packages or receipts. Use separate
    sessions for separate trust domains. A hit reuses a prior successful
    exact evaluation, not evidence of renewed engine/resource execution.
    """
    def __init__(self):
        self._entries={}
        self._generation=0
        self._lock=threading.Lock()

    def clear(self):
        """Discard reuse state; the successful-generation counter is monotonic."""
        if not self._lock.acquire(blocking=False):
            raise WorkflowDenied("workflow_session_busy")
        try:
            self._entries={}
        finally:
            self._lock.release()

    def run(self,plan,assets,*,trusted_sha256,cancel_event=None):
        start=time.monotonic()
        if not self._lock.acquire(blocking=False):
            raise WorkflowDenied("workflow_session_busy")
        try:
            assets=_assets(assets)
            obj=approved_workflow(plan,assets,trusted_sha256)
            deadline=_Deadline(start,obj["limits"]["timeout_ms"],cancel_event)
            revision=_Revision(self._entries)
            def finish(out):
                out["elapsed_ms"]=round((time.monotonic()-start)*1000,3)
                return out
            try:
                raw=_certify(obj,assets,trusted_sha256,deadline,True,revision)
                out=dict(status="completed",reason="certified",package=raw,
                         package_sha256=sha256(raw),stages=len(obj["stages"]),
                         generation=self._generation+1,decisions=revision.decisions,
                         computed=sum(d["action"]=="computed" for d in revision.decisions),
                         reused=sum(d["action"]=="reused" for d in revision.decisions))
                # Commit only after all stages, lineage, global deadline and
                # compact-package bound succeed. Failed revisions cannot
                # evict, seed, or otherwise alter the last complete generation.
                deadline.check()
                self._entries=revision.entries
                self._generation+=1
                return finish(out)
            except _Stop as exc:
                return finish(dict(status="interrupted",reason=str(exc)))
            except WorkflowDenied as exc:
                return finish(dict(status="rejected",reason=exc.code,stage=exc.stage))
        finally:
            self._lock.release()


def verify_workflow(package,plan,assets,*,trusted_sha256,cancel_event=None):
    """Reconstruct all claims and handoffs; never run the interpreter."""
    start=time.monotonic()
    assets=_assets(assets)
    obj=approved_workflow(plan,assets,trusted_sha256)
    require(type(package) is bytes and 0<len(package)<=obj["limits"]["max_package_bytes"],
            "workflow_package_limit")
    deadline=_Deadline(start,obj["limits"]["timeout_ms"],cancel_event)
    try:
        expected=_certify(obj,assets,trusted_sha256,deadline,False)
    except _Stop as exc:
        raise WorkflowDenied(str(exc)) from None
    require(package==expected,"workflow_package_mismatch")
    return dict(verified=True,workflow_sha256=trusted_sha256,package_sha256=sha256(package),
                stages=len(obj["stages"]),handoff_segments=sum(len(s["input"].get("segments",[])) for s in obj["stages"]))


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    sub=ap.add_subparsers(dest="command",required=True)
    for command in ("seal","run","verify"):
        p=sub.add_parser(command)
        p.add_argument("spec" if command=="seal" else "plan",type=Path)
        p.add_argument("--bind",action="append",default=[],metavar="ALIAS=FILE")
        if command!="seal":p.add_argument("--trust-sha256",required=True)
        if command=="verify":p.add_argument("package",type=Path)
        else:p.add_argument("--out",type=Path,required=True)
    args=ap.parse_args()
    try:
        assets=_bindings(args.bind)
        if args.command=="seal":
            src=seal_workflow(_json(_read(args.spec,MAX_PLAN)),assets)
            with args.out.open("xb") as f:f.write(src)
            print(json.dumps(dict(workflow_sha256=sha256(src),plan=json.loads(src)),indent=2))
        elif args.command=="run":
            out=run_workflow(_read(args.plan,MAX_PLAN),assets,trusted_sha256=args.trust_sha256)
            if out["status"]=="completed":
                with args.out.open("xb") as f:f.write(out.pop("package"))
            print(json.dumps(out,indent=2))
            if out["status"]!="completed":raise SystemExit(3 if out["status"]=="interrupted" else 2)
        else:
            print(json.dumps(verify_workflow(_read(args.package,MAX_PACKAGE),_read(args.plan,MAX_PLAN),
                              assets,trusted_sha256=args.trust_sha256),indent=2))
    except (WorkflowDenied,CapabilityDenied,ValueError,OSError) as exc:
        ap.error(str(exc))


if __name__=="__main__":
    main()
