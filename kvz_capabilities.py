"""Exact least-authority manifests, input snapshots and execution receipts.

The authority is a caller-trusted manifest hash, not a program's own request.
This mediates Kivrenza language inputs; it is not an OS sandbox.
"""
import argparse
import base64
from collections import Counter
import hashlib
import hmac
import json
from pathlib import Path
import re
import time

MANIFEST = "kivrenza.capability-manifest/1"
RECEIPT = "kivrenza.capability-receipt/1"
MAX_SOURCE = 1024 * 1024
MAX_CSV = 8 * 1024 * 1024
MAX_TOTAL = 16 * 1024 * 1024
MAX_ASSETS = 64
MAX_MANIFEST = 128 * 1024
MAX_BUNDLE = 25 * 1024 * 1024

NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_ .-]{0,114}\.(?:csv|kvz)", re.I | re.ASCII)
RESERVED = re.compile(r"CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9]", re.I | re.ASCII)
DIGEST = re.compile(r"[0-9a-f]{64}")


class CapabilityDenied(Exception):
    """Stable denial code; no input bytes or physical paths in the diagnostic."""
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def require(condition, code):
    if not condition:
        raise CapabilityDenied(code)


def sha256(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True,
                      separators=(",",":"), allow_nan=False).encode("utf-8")


def _unique(pairs):
    obj = {}
    for key, value in pairs:
        require(key not in obj, "duplicate_json_key")
        obj[key] = value
    return obj


def _json(raw):
    try:
        return json.loads(raw, object_pairs_hook=_unique,
                          parse_constant=lambda _: require(False,"invalid_json"))
    except (ValueError, TypeError, RecursionError):
        raise CapabilityDenied("invalid_json") from None


def _safe(name):
    return (isinstance(name,str) and bool(NAME.fullmatch(name))
            and not RESERVED.fullmatch(name.split(".",1)[0].rstrip())
            and not name.rsplit(".",1)[0].endswith((" ",".")))


def _kind(name):
    require(_safe(name), "unsafe_alias")
    return "read_csv" if name.lower().endswith(".csv") else "import_module"


def _snapshot(source, files):
    require(type(source) is bytes and 0<len(source)<=MAX_SOURCE, "source_limit")
    require(isinstance(files,dict) and len(files)<=MAX_ASSETS,"asset_limit")
    result, folded, total = {}, set(), 0
    for name, raw in files.items():
        kind = _kind(name)
        require(name.casefold() not in folded,"alias_collision")
        folded.add(name.casefold())
        limit = MAX_CSV if kind=="read_csv" else MAX_SOURCE
        require(type(raw) is bytes and len(raw)<=limit,"asset_size_limit")
        total += len(raw)
        require(total<=MAX_TOTAL,"total_input_limit")
        result[name]=raw
    return result


def _dependency_graph(source, files):
    """Discover static language input requirements from the approved bytes."""
    from kvz_frontend import parse_source
    from kvz_source import statements
    from kvz_language import parse as parse_model
    from kvz_worlds import parse as parse_worlds

    edges, used, active, complete = set(), set(), set(), set()

    def bind(origin, alias, operation):
        require(_kind(alias)==operation,"unsupported_input_kind")
        require(alias in files,"missing_grant")
        edges.add((origin,operation,alias))
        used.add(alias)

    def model(raw):
        return parse_model(raw.decode("utf-8-sig")).body

    def module(alias):
        require(alias not in active,"module_cycle")
        if alias in complete:
            return
        active.add(alias)
        body = model(files[alias])
        require(bool(body),"invalid_module")
        for item in body:
            require(item.kind in ("import","define"),"impure_module")
            if item.kind=="import":
                bind(alias,item.name,"import_module")
                module(item.name)
        active.remove(alias)
        complete.add(alias)

    try:
        text=source.decode("utf-8-sig")
        parsed=parse_source(text)
        if parsed.paired or parsed.claim:
            bind("$program",(parsed.paired or parsed.claim).file,"read_csv")
        elif parsed.question:
            bind("$program",parsed.question[0],"read_csv")
        elif parsed.effect:
            bind("$program",parsed.effect[1],"read_csv")
        elif parsed.form=="pipeline":
            lines=list(statements(text))
            take=re.fullmatch(r'take\s+"([^"\n]+)"',lines[0][1]) if lines else None
            require(take is not None,"invalid_program")
            bind("$program",take[1],"read_csv")
            for _,line in lines[1:]:
                join=re.fullmatch(r'connect\s+"([^"\n]+)"\s+by\s+[A-Za-z_]\w*',line)
                if join:
                    bind("$program",join[1],"read_csv")
        elif parsed.form=="model":
            for item in model(source):
                if item.kind=="each":
                    bind("$program",item.name,"read_csv")
                elif item.kind=="import":
                    bind("$program",item.name,"import_module")
                    module(item.name)
        elif parsed.form=="worlds":
            parse_worlds(text)
        else:
            require(False,"unsupported_program")
    except (ValueError, SyntaxError, RecursionError, UnicodeError, IndexError):
        raise CapabilityDenied("invalid_program") from None
    require(used==set(files),"unused_grant")
    return [dict(origin=origin,operation=op,alias=name)
            for origin,op,name in sorted(edges)]


def grant(source, files):
    """Create canonical, exact grants from trusted explicit bytes; no filesystem IO."""
    files=_snapshot(source,files)
    graph=_dependency_graph(source,files)
    obj=dict(schema=MANIFEST, program=dict(bytes=len(source),sha256=sha256(source)),
             inputs=[dict(alias=name,operation=_kind(name),bytes=len(raw),sha256=sha256(raw))
                     for name,raw in sorted(files.items())], dependencies=graph)
    raw=canonical(obj)
    require(len(raw)<=MAX_MANIFEST,"manifest_limit")
    return raw


def _approved(manifest, trusted_sha256):
    require(type(manifest) is bytes and 0<len(manifest)<=MAX_MANIFEST,"manifest_limit")
    require(isinstance(trusted_sha256,str) and DIGEST.fullmatch(trusted_sha256) is not None,
            "invalid_approval_hash")
    require(hmac.compare_digest(sha256(manifest),trusted_sha256),"approval_hash_mismatch")
    obj=_json(manifest)
    require(isinstance(obj,dict) and set(obj)=={"schema","program","inputs","dependencies"}
            and obj.get("schema")==MANIFEST,"invalid_manifest")
    try:
        encoded=canonical(obj)
    except (ValueError,TypeError,RecursionError):
        raise CapabilityDenied("invalid_manifest") from None
    require(encoded==manifest,"noncanonical_manifest")
    _validate_manifest_shape(obj)
    return obj


def _valid_digest(value):
    return isinstance(value,str) and DIGEST.fullmatch(value) is not None


def _validate_manifest_shape(obj):
    """Receipt verification must also reject structurally invalid grants."""
    program,inputs,edges=obj["program"],obj["inputs"],obj["dependencies"]
    require(isinstance(program,dict) and set(program)=={"bytes","sha256"}
            and type(program["bytes"]) is int and 0<program["bytes"]<=MAX_SOURCE
            and _valid_digest(program["sha256"]),"invalid_manifest")
    require(isinstance(inputs,list) and len(inputs)<=MAX_ASSETS
            and isinstance(edges,list),"invalid_manifest")
    by_name,folded,total={},set(),0
    for item in inputs:
        require(isinstance(item,dict) and set(item)=={"alias","operation","bytes","sha256"}
                and _safe(item["alias"]),"invalid_manifest")
        name,kind,n=item["alias"],item["operation"],item["bytes"]
        require(name.casefold() not in folded and _kind(name)==kind
                and type(n) is int and 0<=n<=(MAX_CSV if kind=="read_csv" else MAX_SOURCE)
                and _valid_digest(item["sha256"]),"invalid_manifest")
        by_name[name]=kind
        folded.add(name.casefold())
        total+=n
    require(total<=MAX_TOTAL and list(by_name)==sorted(by_name),"invalid_manifest")
    keys=[]
    for edge in edges:
        require(isinstance(edge,dict) and set(edge)=={"origin","operation","alias"}
                and all(isinstance(v,str) for v in edge.values()),"invalid_manifest")
        origin,op,name=edge["origin"],edge["operation"],edge["alias"]
        require(name in by_name and by_name[name]==op and
                (origin=="$program" or (by_name.get(origin)=="import_module" and op=="import_module")),
                "invalid_manifest")
        keys.append((origin,op,name))
    require(keys==sorted(set(keys)),"invalid_manifest")
    adjacent={}
    for origin,_,name in keys:
        adjacent.setdefault(origin,[]).append(name)
    reachable,active=set(),set()
    def visit(name):
        require(name not in active,"invalid_manifest")
        if name in reachable:
            return
        active.add(name)
        for child in adjacent.get(name,()):
            visit(child)
        active.remove(name)
        reachable.add(name)
    visit("$program")
    require(reachable==set(by_name)|{"$program"},"invalid_manifest")
    # Exact graph/closure equality is independently checked against the
    # actual source and module bytes before execution.


class _Input:
    __slots__=("_namespace","_name")
    def __init__(self, namespace, name):
        self._namespace,self._name=namespace,name
    def read_bytes(self):
        return self._namespace.read(self._name)


class CapabilityFiles:
    """No Path interface, directory enumeration, fallback or writable handle."""
    def __init__(self, files, approved, trusted_hash):
        self._files=dict(files)
        self._approved=approved
        self._trusted_hash=trusted_hash
        self._reads=Counter()

    def __truediv__(self,name):
        require(_safe(name) and name in self._files,"runtime_denied")
        return _Input(self,name)

    def read(self,name):
        require(_safe(name) and name in self._files,"runtime_denied")
        self._reads[name]+=1
        return self._files[name]

    def receipt(self, report_bytes):
        require(set(self._reads)==set(self._files),"read_set_mismatch")
        return dict(schema=RECEIPT,manifest_sha256=self._trusted_hash,
                    program_sha256=self._approved["program"]["sha256"],
                    report_sha256=sha256(report_bytes),
                    reads=[dict(item,reads=self._reads[item["alias"]])
                           for item in self._approved["inputs"]])


def _check_binding(source,files,manifest,trusted_sha256):
    obj=_approved(manifest,trusted_sha256)
    files=_snapshot(source,files)
    require(obj["program"]==dict(bytes=len(source),sha256=sha256(source)),
            "manifest_input_mismatch")
    approved_names={item["alias"] for item in obj["inputs"]}
    require(approved_names.issubset(files),"missing_grant")
    require(set(files)==approved_names,"unused_grant")
    actual=[dict(alias=name,operation=_kind(name),bytes=len(raw),sha256=sha256(raw))
            for name,raw in sorted(files.items())]
    require(actual==obj["inputs"],"manifest_input_mismatch")
    return obj,files


def _prepare(source, files, manifest, trusted_sha256):
    obj,files=_check_binding(source,files,manifest,trusted_sha256)
    require(grant(source,files)==manifest,"manifest_input_mismatch")
    return source,CapabilityFiles(files,obj,trusted_sha256)


def _encode(raw):
    return base64.b64encode(raw).decode("ascii")


def _decode(text):
    require(isinstance(text,str),"invalid_bundle")
    try:
        return base64.b64decode(text,validate=True)
    except (ValueError,TypeError):
        raise CapabilityDenied("invalid_bundle") from None


def _bundle(source, files, manifest, trusted_sha256):
    # Validate sizes before encoding; approval, exact graph and content
    # integrity are revalidated within the guarded worker.
    files=_snapshot(source,files)
    require(type(manifest) is bytes and 0<len(manifest)<=MAX_MANIFEST,"manifest_limit")
    require(isinstance(trusted_sha256,str) and DIGEST.fullmatch(trusted_sha256) is not None,
            "invalid_approval_hash")
    raw=canonical(dict(source=_encode(source),manifest=_encode(manifest),
                       trusted_sha256=trusted_sha256,
                       files={name:_encode(data) for name,data in files.items()}))
    require(len(raw)<=MAX_BUNDLE,"bundle_limit")
    return raw


def prepare_bundle(raw):
    require(type(raw) is bytes and len(raw)<=MAX_BUNDLE,"bundle_limit")
    obj=_json(raw)
    require(isinstance(obj,dict) and set(obj)=={"source","manifest","trusted_sha256","files"}
            and isinstance(obj["files"],dict) and len(obj["files"])<=MAX_ASSETS,"invalid_bundle")
    return _prepare(_decode(obj["source"]),{k:_decode(v) for k,v in obj["files"].items()},
                    _decode(obj["manifest"]),obj["trusted_sha256"])


def verify_receipt(receipt, manifest, report, trusted_sha256):
    """Check receipt consistency with the trusted manifest and exact report.

    This is not remote attestation or independent proof of execution.
    """
    obj=_approved(manifest,trusted_sha256)
    require(isinstance(receipt,dict) and set(receipt)=={"schema","manifest_sha256",
            "program_sha256","report_sha256","reads"} and receipt["schema"]==RECEIPT
            and receipt["manifest_sha256"]==trusted_sha256,"invalid_receipt")
    program, inputs = obj.get("program"),obj.get("inputs")
    require(isinstance(program,dict) and isinstance(inputs,list)
            and isinstance(report,dict) and receipt["program_sha256"]==program.get("sha256")
            and report.get("program_sha256")==program.get("sha256")
            and receipt["report_sha256"]==sha256(canonical(report)),"receipt_hash_mismatch")
    reads=receipt["reads"]
    require(isinstance(reads,list) and len(reads)==len(inputs),"receipt_read_mismatch")
    for actual, grant_item in zip(reads,inputs):
        require(isinstance(actual,dict) and isinstance(grant_item,dict)
                and type(actual.get("reads")) is int and actual["reads"]>0
                and {k:v for k,v in actual.items() if k!="reads"}==grant_item,
                "receipt_read_mismatch")
    return True


def run_capability(source, files, manifest, *, trusted_sha256, timeout_ms=30_000,
                   max_work=None, max_report_bytes=8*1024*1024, cancel_event=None,
                   index_mib=16):
    """Execute only the explicit approved byte snapshot in a guarded worker."""
    from kvz_guard import _run_capability_bundle, _validated_limits, _envelope
    limits=_validated_limits(timeout_ms,max_work,max_report_bytes,index_mib)
    start=time.monotonic()
    def interruption():
        reason=("cancelled" if cancel_event is not None and cancel_event.is_set()
                else "deadline" if time.monotonic()-start>=timeout_ms/1000 else None)
        if reason:
            result=_envelope("interrupted",reason,limits)
            result["elapsed_ms"]=round((time.monotonic()-start)*1000,3)
            return result
        return None
    stopped=interruption()
    if stopped:
        return stopped
    try:
        # Parent checks authority and exact bytes before staging anything.
        # Child independently rechecks binding and dependency closure.
        _,files=_check_binding(source,files,manifest,trusted_sha256)
        stopped=interruption()
        if stopped:
            return stopped
        bundle=_bundle(source,files,manifest,trusted_sha256)
    except CapabilityDenied as exc:
        stopped=interruption()
        if stopped:
            return stopped
        work=None if max_work is None else dict(limit=max_work,used=0,by_kind={})
        result=_envelope("rejected","capability_denied",limits,work,denial=exc.code)
        result["elapsed_ms"]=round((time.monotonic()-start)*1000,3)
        return result
    return _run_capability_bundle(bundle,manifest,trusted_sha256,timeout_ms,max_work,
                                  max_report_bytes,cancel_event,index_mib,start)


def _read(path,limit):
    with Path(path).open("rb") as f:
        data=f.read(limit+1)
    require(len(data)<=limit,"asset_size_limit")
    return data


def _bindings(items):
    require(len(items)<=MAX_ASSETS,"asset_limit")
    files,folded,total={},set(),0
    for item in items:
        require("=" in item,"invalid_binding")
        alias,path=item.split("=",1)
        kind=_kind(alias)
        require(alias.casefold() not in folded,"alias_collision")
        folded.add(alias.casefold())
        raw=_read(path,min(MAX_TOTAL-total,MAX_CSV if kind=="read_csv" else MAX_SOURCE))
        files[alias]=raw
        total+=len(raw)
    return files


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="operation",required=True)
    for name in ("grant","run"):
        task=sub.add_parser(name)
        task.add_argument("program",type=Path)
        task.add_argument("--bind",action="append",default=[],metavar="ALIAS=FILE")
        task.add_argument("--manifest",type=Path,required=True)
        if name=="run":
            task.add_argument("--trust-sha256",required=True)
            task.add_argument("--timeout-ms",type=int,default=30000)
            task.add_argument("--max-work",type=int)
            task.add_argument("--max-report-bytes",type=int,default=8*1024*1024)
    args=parser.parse_args()
    try:
        if args.operation=="grant":
            manifest=grant(_read(args.program,MAX_SOURCE),_bindings(args.bind))
            with args.manifest.open("xb") as f:
                f.write(manifest)
            print(json.dumps(dict(manifest_sha256=sha256(manifest),manifest=json.loads(manifest)),indent=2))
        else:
            manifest=_read(args.manifest,MAX_MANIFEST)
            _approved(manifest,args.trust_sha256)
            outcome=run_capability(_read(args.program,MAX_SOURCE),_bindings(args.bind),manifest,
                                   trusted_sha256=args.trust_sha256,timeout_ms=args.timeout_ms,
                                   max_work=args.max_work,max_report_bytes=args.max_report_bytes)
            print(json.dumps(outcome,indent=2))
            if outcome["status"]!="completed":
                raise SystemExit(3 if outcome["status"]=="interrupted" else 2)
    except (CapabilityDenied,ValueError,OSError) as exc:
        parser.error(str(exc))


if __name__=="__main__":
    main()
