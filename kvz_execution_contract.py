"""Trusted, composable preconditions and release postconditions for Kivrenza."""
import argparse
import csv
from datetime import date
from fractions import Fraction
import io
import json
from pathlib import Path
import re
import time

from kvz_capabilities import (CapabilityDenied, MAX_BUNDLE, MAX_MANIFEST, MAX_SOURCE,
    _approved, _check_binding, _bundle, _bindings, _encode, _decode, _json, _read,
    canonical, prepare_bundle, sha256, verify_receipt)

SCHEMA="kivrenza.execution-contract/1"
RECEIPT="kivrenza.contract-receipt/1"
MAX_CONTRACT=128*1024
MAX_CONTRACT_BUNDLE=MAX_BUNDLE+3*MAX_CONTRACT
MAX_RULES=64
MAX_ROWS=100000
MAX_COLUMNS=128
ID=re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,63}")
DECIMAL=re.compile(r"[+-]?[0-9]+(?:\.[0-9]+)?")
INTEGER=re.compile(r"[+-]?[0-9]+")
RATIONAL=re.compile(r"[+-]?[0-9]+/[1-9][0-9]*")
TYPES={"text","nonempty","integer","decimal","date"}
OUT_TYPES={"object","array","string","integer","boolean","null","exact-number"}
OPS={"eq","ge","gt","le","lt","exists","type","size_le"}


class ContractDenied(Exception):
    def __init__(self,code,rule=None,stage="approval"):
        self.code,self.rule,self.stage=code,rule,stage
        super().__init__(code)


class _Stopped(Exception):
    pass


def require(ok,code="invalid_contract",rule=None,stage="approval"):
    if not ok:
        raise ContractDenied(code,rule,stage)


def _number(value):
    if type(value) is int:
        require(value.bit_length()<=2048,"nonexact_number")
        return Fraction(value)
    require(isinstance(value,str) and len(value)<=256
            and (DECIMAL.fullmatch(value) or RATIONAL.fullmatch(value)),"nonexact_number")
    return Fraction(value)


def _column(name):
    return isinstance(name,str) and 0<len(name)<=128 and not any(ord(c)<32 for c in name)


def _columns(items):
    return (isinstance(items,list) and 0<len(items)<=MAX_COLUMNS
            and all(_column(x) for x in items) and len(set(items))==len(items))


def _pointer(path):
    require(isinstance(path,str) and len(path)<=512 and (path=="" or path.startswith("/")))
    require(not re.search(r"~(?![01])",path))
    tokens=[] if path=="" else [x.replace("~1","/").replace("~0","~") for x in path[1:].split("/")]
    require(len(tokens)<=32)
    return tokens


def _limits(value):
    from kvz_guard import _validated_limits
    require(isinstance(value,dict) and set(value)=={"timeout_ms","max_work","max_report_bytes"})
    try:
        _validated_limits(value["timeout_ms"],value["max_work"],value["max_report_bytes"],16)
    except ValueError:
        raise ContractDenied("invalid_limits") from None
    return dict(value)


def _normalise(spec,manifest_obj):
    require(isinstance(spec,dict) and set(spec)=={"limits","requires","ensures"})
    limits=_limits(spec["limits"])
    pre,post=spec["requires"],spec["ensures"]
    require(isinstance(pre,list) and isinstance(post,list) and len(pre)+len(post)<=MAX_RULES)
    grants={x["alias"] for x in manifest_obj["inputs"] if x["operation"]=="read_csv"}
    ids=set()
    for rule in pre+post:
        require(isinstance(rule,dict) and isinstance(rule.get("id"),str)
                and ID.fullmatch(rule["id"]) and rule["id"] not in ids)
        ids.add(rule["id"])
    for rule in pre:
        kind=rule.get("kind")
        if kind=="csv":
            require(set(rule)=={"id","kind","alias","columns","allow_extra","min_rows","max_rows","unique"})
            alias,columns=rule["alias"],rule["columns"]
            require(isinstance(alias,str) and alias in grants,"ungranted_contract_input")
            require(isinstance(columns,dict) and _columns(list(columns)) and
                    all(isinstance(v,str) and v in TYPES for v in columns.values()))
            lo,hi=rule["min_rows"],rule["max_rows"]
            require(type(lo) is int and type(hi) is int and 0<=lo<=hi<=MAX_ROWS
                    and type(rule["allow_extra"]) is bool)
            unique=rule["unique"]
            require(isinstance(unique,list) and len(unique)<=16)
            for key in unique:
                require(_columns(key) and set(key).issubset(columns))
            require(len({tuple(x) for x in unique})==len(unique))
        elif kind=="foreign_key":
            require(set(rule)=={"id","kind","source","source_columns","target","target_columns"})
            require(all(isinstance(rule[k],str) and rule[k] in grants for k in ("source","target")),
                    "ungranted_contract_input")
            require(_columns(rule["source_columns"]) and _columns(rule["target_columns"]) and
                    len(rule["source_columns"])==len(rule["target_columns"]))
        else:
            require(False,"invalid_rule_kind")
    for rule in post:
        op=rule.get("op")
        require(isinstance(op,str) and op in OPS and set(rule)==({"id","path","op"} if op=="exists" else {"id","path","op","value"}))
        _pointer(rule["path"])
        if op=="exists":
            continue
        v=rule["value"]
        if op=="eq":
            require(type(v) in (str,int,bool,type(None)) and (not isinstance(v,str) or len(v)<=4096)
                    and (type(v) is not int or v.bit_length()<=2048))
        elif op in {"ge","gt","le","lt"}:
            _number(v)
        elif op=="type":
            require(isinstance(v,str) and v in OUT_TYPES)
        elif op=="size_le":
            require(type(v) is int and 0<=v<=MAX_ROWS)
    return dict(limits=limits,requires=sorted(pre,key=lambda x:x["id"]),
                ensures=sorted(post,key=lambda x:x["id"]))


def seal_contract(manifest,spec):
    """Trusted operator constructs an exact manifest-bound policy."""
    approved=_approved(manifest,sha256(manifest))
    spec=_normalise(spec,approved)
    raw=canonical(dict(schema=SCHEMA,manifest_sha256=sha256(manifest),**spec))
    require(len(raw)<=MAX_CONTRACT,"contract_limit")
    return raw


def approved_contract(raw,trusted_sha256,manifest):
    require(type(raw) is bytes and 0<len(raw)<=MAX_CONTRACT,"contract_limit")
    require(isinstance(trusted_sha256,str) and sha256(raw)==trusted_sha256,"contract_hash_mismatch")
    try:
        obj=_json(raw)
        require(isinstance(obj,dict) and set(obj)=={"schema","manifest_sha256","limits","requires","ensures"}
                and obj["schema"]==SCHEMA and obj["manifest_sha256"]==sha256(manifest),"manifest_contract_mismatch")
        expected=seal_contract(manifest,{k:obj[k] for k in ("limits","requires","ensures")})
        require(raw==expected,"noncanonical_contract")
        return obj
    except CapabilityDenied as exc:
        raise ContractDenied(exc.code) from None
    except (TypeError,ValueError,RecursionError):
        raise ContractDenied("invalid_contract") from None


def compose(manifest,contracts):
    """Conjunction; identical IDs deduplicate, conflicting IDs fail closed."""
    require(isinstance(contracts,(list,tuple)) and 0<len(contracts)<=MAX_RULES)
    objects=[approved_contract(c,sha256(c),manifest) for c in contracts]
    limits={}
    for key in ("timeout_ms","max_work","max_report_bytes"):
        finite=[obj["limits"][key] for obj in objects if obj["limits"][key] is not None]
        limits[key]=min(finite) if finite else None
    rules={}
    for obj in objects:
        for phase in ("requires","ensures"):
            for rule in obj[phase]:
                pair=(phase,rule)
                require(rule["id"] not in rules or canonical(rules[rule["id"]])==canonical(pair),
                        "conflicting_rule_id")
                rules[rule["id"]]=pair
    return seal_contract(manifest,dict(limits=limits,requires=[r for phase,r in rules.values() if phase=="requires"],
                                        ensures=[r for phase,r in rules.values() if phase=="ensures"]))


def _csv(raw,rule,check):
    try:
        reader=csv.reader(io.StringIO(raw.decode("utf-8-sig"),newline=""),strict=True)
        header=next(reader,[])
        require(_columns(header),"invalid_csv_header",rule,"preflight")
        rows=[]
        for row in reader:
            if len(rows)%256==0:
                check()
            require(len(row)==len(header),"malformed_csv_row",rule,"preflight")
            require(len(rows)<MAX_ROWS,"contract_row_limit",rule,"preflight")
            rows.append(row)
        return header,rows
    except (UnicodeError,csv.Error):
        raise ContractDenied("malformed_csv",rule,"preflight") from None


def _typed(value,kind):
    if kind=="text": return True
    if kind=="nonempty": return bool(value.strip())
    if kind=="integer": return len(value)<=256 and INTEGER.fullmatch(value) is not None
    if kind=="decimal": return len(value)<=256 and DECIMAL.fullmatch(value) is not None
    try:
        return len(value)==10 and date.fromisoformat(value).isoformat()==value
    except ValueError:
        return False


def check_preconditions(obj,files,check=lambda:None):
    """Read approved bytes, cache tables once per phase, never emit cell values."""
    cached={}
    def table(alias,rid):
        require(alias in files,"missing_contract_input",rid,"preflight")
        if alias not in cached:
            cached[alias]=_csv(files[alias],rid,check)
        return cached[alias]
    def positions(header,keys,rid):
        require(set(keys).issubset(header),"required_column_missing",rid,"preflight")
        return [header.index(k) for k in keys]
    def keys(rows,pos,check):
        for i,row in enumerate(rows):
            if i%256==0: check()
            yield tuple(row[p] for p in pos)
    done=[]
    for rule in obj["requires"]:
        check()
        rid=rule["id"]
        if rule["kind"]=="csv":
            header,rows=table(rule["alias"],rid)
            required=rule["columns"]
            pos=positions(header,required,rid)
            require(rule["allow_extra"] or set(header)==set(required),"extra_columns",rid,"preflight")
            require(rule["min_rows"]<=len(rows)<=rule["max_rows"],"row_count",rid,"preflight")
            for i,row in enumerate(rows):
                if i%256==0: check()
                require(all(_typed(row[p],kind) for p,kind in zip(pos,required.values())),
                        "column_type",rid,"preflight")
            for key in rule["unique"]:
                seen=set()
                for item in keys(rows,positions(header,key,rid),check):
                    require(all(x!="" for x in item) and item not in seen,"unique_key",rid,"preflight")
                    seen.add(item)
        else:
            sh,sr=table(rule["source"],rid)
            th,tr=table(rule["target"],rid)
            target=set()
            for item in keys(tr,positions(th,rule["target_columns"],rid),check):
                require(all(x!="" for x in item),"foreign_key",rid,"preflight")
                target.add(item)
            for item in keys(sr,positions(sh,rule["source_columns"],rid),check):
                require(all(x!="" for x in item) and item in target,"foreign_key",rid,"preflight")
        done.append(rid)
    check()
    return done


def _at(report,path):
    value=report
    for token in _pointer(path):
        if isinstance(value,dict) and token in value:
            value=value[token]
        elif isinstance(value,list) and re.fullmatch(r"0|[1-9][0-9]{0,8}",token) and int(token)<len(value):
            value=value[int(token)]
        else:
            raise ContractDenied("output_path_missing")
    return value


def _out_type(value,kind):
    if kind=="exact-number":
        try: _number(value); return True
        except ContractDenied: return False
    return type(value) is {"object":dict,"array":list,"string":str,"integer":int,"boolean":bool,"null":type(None)}[kind]


def check_postconditions(obj,report):
    done=[]
    for rule in obj["ensures"]:
        rid,op=rule["id"],rule["op"]
        try:
            got=_at(report,rule["path"])
            if op=="exists": ok=True
            elif op=="type": ok=_out_type(got,rule["value"])
            elif op=="eq": ok=type(got) is type(rule["value"]) and got==rule["value"]
            elif op=="size_le": ok=isinstance(got,(dict,list,str)) and len(got)<=rule["value"]
            else:
                left,right=_number(got),_number(rule["value"])
                ok={"ge":left>=right,"gt":left>right,"le":left<=right,"lt":left<right}[op]
            require(ok,"postcondition_failed")
        except ContractDenied as exc:
            raise ContractDenied(exc.code,rid,"postcondition") from None
        done.append(rid)
    return done


def make_receipt(obj,h,report,pre):
    return dict(schema=RECEIPT,contract_sha256=h,manifest_sha256=obj["manifest_sha256"],
                report_sha256=sha256(canonical(report)),preconditions=pre,
                postconditions=check_postconditions(obj,report))


def verify_contract_receipt(receipt,contract,manifest,source,files,report,capability_receipt,trusted_sha256):
    obj=approved_contract(contract,trusted_sha256,manifest)
    _,files=_check_binding(source,files,manifest,obj["manifest_sha256"])
    verify_receipt(capability_receipt,manifest,report,obj["manifest_sha256"])
    expected=make_receipt(obj,trusted_sha256,report,check_preconditions(obj,files))
    require(receipt==expected,"contract_receipt_mismatch")
    return True


def prepare_contract_bundle(raw,limits,index_mib):
    require(type(raw) is bytes and len(raw)<=MAX_CONTRACT_BUNDLE,"contract_bundle_limit")
    bundle=_json(raw)
    require(isinstance(bundle,dict) and "contract" in bundle and "trusted_contract" in bundle)
    contract=_decode(bundle.pop("contract"))
    h=bundle.pop("trusted_contract")
    manifest=_decode(bundle.get("manifest"))
    obj=approved_contract(contract,h,manifest)
    require(bundle.get("trusted_sha256")==obj["manifest_sha256"],"manifest_contract_mismatch")
    require(index_mib==16 and all(limits[k]==v for k,v in obj["limits"].items()),"contract_limits_mismatch")
    source,base=prepare_bundle(canonical(bundle))
    pre=check_preconditions(obj,base._files)
    return source,base,obj,h,pre


def run_contract(source,files,manifest,contract,*,trusted_sha256,cancel_event=None):
    """Approved contract controls limits; no caller override can widen them."""
    from kvz_guard import _validated_limits,_envelope,_supervise
    start=time.monotonic()
    obj=approved_contract(contract,trusted_sha256,manifest)
    config=obj["limits"]
    timeout,work,report_limit=(config[k] for k in ("timeout_ms","max_work","max_report_bytes"))
    limits=_validated_limits(timeout,work,report_limit,16)
    def stop():
        if cancel_event is not None and cancel_event.is_set(): raise _Stopped("cancelled")
        if time.monotonic()-start>=timeout/1000: raise _Stopped("deadline")
    def finish(out):
        out["elapsed_ms"]=round((time.monotonic()-start)*1000,3)
        return out
    try:
        stop()
        _,files=_check_binding(source,files,manifest,obj["manifest_sha256"])
        pre=check_preconditions(obj,files,stop)
        bundle=_json(_bundle(source,files,manifest,obj["manifest_sha256"]))
        bundle.update(contract=_encode(contract),trusted_contract=trusted_sha256)
        payload=canonical(bundle)
        require(len(payload)<=MAX_CONTRACT_BUNDLE,"contract_bundle_limit")
        stop()
    except _Stopped as exc:
        return finish(_envelope("interrupted",str(exc),limits))
    except (CapabilityDenied,ContractDenied) as exc:
        try:
            stop()
        except _Stopped as stopped:
            return finish(_envelope("interrupted",str(stopped),limits))
        ledger=None if work is None else dict(limit=work,used=0,by_kind={})
        if isinstance(exc,CapabilityDenied):
            return finish(_envelope("rejected","capability_denied",limits,ledger,denial=exc.code))
        return finish(_envelope("rejected","contract_denied",limits,ledger,denial=exc.code,
                                contract_stage=exc.stage,rule=exc.rule))
    out=_supervise(None,timeout,work,report_limit,cancel_event,16,
                   capability=(payload,manifest,obj["manifest_sha256"]),deadline_base=start,
                   execution_contract=(obj,trusted_sha256,pre))
    return finish(out)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    sub=ap.add_subparsers(dest="command",required=True)
    seal=sub.add_parser("seal")
    seal.add_argument("spec",type=Path);seal.add_argument("--manifest",type=Path,required=True)
    seal.add_argument("--out",type=Path,required=True)
    merge=sub.add_parser("compose")
    merge.add_argument("contracts",type=Path,nargs="+");merge.add_argument("--manifest",type=Path,required=True)
    merge.add_argument("--out",type=Path,required=True)
    run=sub.add_parser("run")
    run.add_argument("program",type=Path);run.add_argument("--bind",action="append",default=[])
    run.add_argument("--manifest",type=Path,required=True);run.add_argument("--contract",type=Path,required=True)
    run.add_argument("--trust-sha256",required=True)
    args=ap.parse_args()
    try:
        manifest=_read(args.manifest,MAX_MANIFEST)
        if args.command=="run":
            contract=_read(args.contract,MAX_CONTRACT)
            approved_contract(contract,args.trust_sha256,manifest)
            out=run_contract(_read(args.program,MAX_SOURCE),_bindings(args.bind),manifest,contract,
                             trusted_sha256=args.trust_sha256)
            print(json.dumps(out,indent=2))
            if out["status"]!="completed": raise SystemExit(3 if out["status"]=="interrupted" else 2)
        else:
            contract=(seal_contract(manifest,_json(_read(args.spec,MAX_CONTRACT))) if args.command=="seal"
                      else compose(manifest,[_read(p,MAX_CONTRACT) for p in args.contracts]))
            with args.out.open("xb") as output: output.write(contract)
            print(json.dumps(dict(contract_sha256=sha256(contract),contract=json.loads(contract)),indent=2))
    except (ContractDenied,CapabilityDenied,ValueError,OSError) as exc:
        ap.error(str(exc))


if __name__=="__main__":
    main()
