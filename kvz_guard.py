"""Process-supervised execution of trusted local Kivrenza programs.

This is a result-commit protocol, not a filesystem or memory sandbox.
"""
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SCHEMA = "kivrenza.guarded-run/1"
SOURCE_LIMIT = 1024 * 1024
DEFAULT_REPORT_LIMIT = 8 * 1024 * 1024
MAX_REPORT_LIMIT = 64 * 1024 * 1024
MAX_TIMEOUT_MS = 600_000
POLL_SECONDS = 0.025


def _integer(name, value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{name} must be an integer from {low} to {high}")
    return value


def _envelope(status, reason, limits, work=None, **fields):
    return dict(schema=SCHEMA, status=status, reason=reason,
                limits=limits, work=work, **fields)


def guarded_run(program, *, timeout_ms=30_000, max_work=None,
                max_report_bytes=DEFAULT_REPORT_LIMIT, cancel_event=None, index_mib=16):
    """Return an atomic outcome; only status=completed carries a report.

    A timeout/cancel kills and reaps the single child. Work is available only
    for supported statistical CSV comparisons; a deadline covers all modes.
    """
    start = time.monotonic()
    result = _supervise(program, timeout_ms, max_work, max_report_bytes, cancel_event, index_mib)
    result["elapsed_ms"] = round((time.monotonic()-start)*1000, 3)
    return result


def _run_capability_bundle(bundle,manifest,trusted_hash,timeout_ms,max_work,max_report_bytes,
                           cancel_event,index_mib,start):
    result = _supervise(None,timeout_ms,max_work,max_report_bytes,cancel_event,index_mib,
                        capability=(bundle,manifest,trusted_hash),deadline_base=start)
    result["elapsed_ms"] = round((time.monotonic()-start)*1000,3)
    return result


def _validated_limits(timeout_ms,max_work,max_report_bytes,index_mib):
    _integer("timeout_ms",timeout_ms,1,MAX_TIMEOUT_MS)
    _integer("max_report_bytes",max_report_bytes,1,MAX_REPORT_LIMIT)
    _integer("index_mib",index_mib,0,2**31-1)
    if max_work is not None:
        _integer("max_work",max_work,0,2**63-1)
    return dict(timeout_ms=timeout_ms,max_work=max_work,max_report_bytes=max_report_bytes,
                max_source_bytes=SOURCE_LIMIT)


def _supervise(program, timeout_ms, max_work, max_report_bytes, cancel_event, index_mib,
               capability=None,deadline_base=None,execution_contract=None):
    limits = _validated_limits(timeout_ms,max_work,max_report_bytes,index_mib)
    start = time.monotonic() if deadline_base is None else deadline_base
    deadline = start + timeout_ms / 1000
    def stop_reason():
        if cancel_event is not None and cancel_event.is_set():
            return "cancelled"
        if time.monotonic() >= deadline:
            return "deadline"
        return None
    def interrupted(reason):
        return _envelope("interrupted", reason, limits)

    reason = stop_reason()
    if reason:
        return interrupted(reason)
    try:
        with tempfile.TemporaryDirectory(prefix="kivrenza-guard-") as folder:
            destination = Path(folder)/"outcome.json"
            if capability is None:
                source_path=Path(program).resolve()
            else:
                source_path=Path(folder)/"approved-inputs.json"
                with source_path.open("xb") as snapshot:
                    snapshot.write(capability[0])
            command = [sys.executable, "-E", "-B", str(Path(__file__).resolve()),
                       str(source_path), str(destination),
                       json.dumps(limits), str(index_mib)]
            if capability is not None:
                command.append("--contract" if execution_contract is not None else "--capability")
            process = None
            try:
                reason = stop_reason()
                if reason:
                    return interrupted(reason)
                options = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
                process = subprocess.Popen(command, stdin=subprocess.DEVNULL,
                                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                           **options)
                while True:
                    reason = stop_reason()
                    if reason:
                        return interrupted(reason)
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        continue
                    try:
                        code = process.wait(timeout=min(POLL_SECONDS, remaining))
                        break
                    except subprocess.TimeoutExpired:
                        pass
                reason = stop_reason()
                if reason:
                    return interrupted(reason)
                if code:
                    return _envelope("failed", "worker_exit", limits, worker_exit_code=code)
                try:
                    # Bound protocol reading even if a broken worker writes too much.
                    overhead = 65536 if capability is not None else 8192
                    with destination.open("rb") as f:
                        raw = f.read(max_report_bytes + overhead + 1)
                    if len(raw) > max_report_bytes + overhead:
                        raise ValueError("oversized worker envelope")
                    result = json.loads(raw)
                    if not _valid_worker_outcome(result, limits):
                        raise ValueError("invalid worker envelope")
                    if capability is not None and result["status"]=="completed":
                        from kvz_capabilities import verify_receipt, CapabilityDenied
                        try:
                            verify_receipt(result.get("capability_receipt"),capability[1],
                                           result["report"],capability[2])
                        except CapabilityDenied as exc:
                            raise ValueError("invalid capability receipt") from exc
                    elif "capability_receipt" in result:
                        raise ValueError("unexpected capability receipt")
                    if execution_contract is not None and result["status"]=="completed":
                        from kvz_execution_contract import make_receipt, ContractDenied
                        try:
                            obj,h,pre=execution_contract
                            if result.get("contract_receipt")!=make_receipt(obj,h,result["report"],pre):
                                raise ValueError("invalid contract receipt")
                        except ContractDenied as exc:
                            raise ValueError("contract postcondition mismatch") from exc
                    elif "contract_receipt" in result:
                        raise ValueError("unexpected contract receipt")
                except (OSError, ValueError, RecursionError):
                    return _envelope("failed", "invalid_worker_response", limits)
                reason = stop_reason()
                return interrupted(reason) if reason else result
            except KeyboardInterrupt:
                return interrupted("cancelled")
            finally:
                if process is not None:
                    if process.poll() is None:
                        try:
                            process.kill()
                        except OSError:
                            if process.poll() is None:
                                raise
                    process.wait()
    except OSError:
        return _envelope("failed", "supervisor_error", limits)


def _valid_worker_outcome(result, limits):
    """Fail closed on contradictory status, report and work-ledger fields."""
    reasons = {"completed": {"finished"}, "interrupted": {"work_limit","report_limit"},
               "rejected": {"source_limit","unsupported_work_meter","capability_denied","contract_denied"}, "failed": {"program_error"}}
    if not isinstance(result, dict) or result.get("schema") != SCHEMA or result.get("limits") != limits:
        return False
    status, reason = result.get("status"), result.get("reason")
    if not isinstance(status,str) or not isinstance(reason,str) or reason not in reasons.get(status,set()):
        return False
    if ("report" in result) != (status == "completed"):
        return False
    if status == "completed" and not isinstance(result["report"],dict):
        return False
    if "work" not in result:
        return False
    work, limit = result["work"], limits["max_work"]
    if limit is None:
        return work is None and reason != "work_limit" and "next_charge" not in result
    if not isinstance(work,dict) or work.get("limit") != limit:
        return False
    used, kinds = work.get("used"),work.get("by_kind")
    if type(used) is not int or not 0 <= used <= limit or not isinstance(kinds,dict):
        return False
    if any(type(n) is not int or n <= 0 for n in kinds.values()) or sum(kinds.values()) != used:
        return False
    if reason == "work_limit":
        refused=result.get("next_charge")
        return (isinstance(refused,dict) and isinstance(refused.get("kind"),str)
                and type(refused.get("units")) is int and refused["units"] > limit-used)
    return "next_charge" not in result


class _ReportLimit(Exception):
    pass


def _bounded_report(report, limit, *, sort_keys=False):
    """Check compact UTF-8 JSON size incrementally before committing."""
    encoded = bytearray()
    for fragment in json.JSONEncoder(ensure_ascii=True, separators=(",",":"),
                                     allow_nan=False,sort_keys=sort_keys).iterencode(report):
        chunk = fragment.encode("utf-8")
        if len(chunk) > limit-len(encoded):
            raise _ReportLimit()
        encoded.extend(chunk)
    return encoded


def _supported_work(parsed):
    if parsed.question:
        filename = parsed.question[0]
    elif parsed.claim and parsed.claim.budget is None and parsed.claim.strict is None:
        filename = parsed.claim.file
    else:
        return False
    return filename.lower().endswith(".csv")


def _worker(program, destination, limits, index_mib, capability=False, execution_contract=False):
    from kvz_budget import metered, WorkLimit
    from kivrenza import _execute, parse_source, index_budget
    from kvz_capabilities import prepare_bundle, CapabilityDenied, MAX_BUNDLE
    from kvz_execution_contract import ContractDenied, prepare_contract_bundle, make_receipt, MAX_CONTRACT_BUNDLE
    blob = None
    with metered(limits["max_work"]) as meter:
        def snapshot():
            return meter.snapshot() if meter is not None else None
        def outcome(status, reason, **fields):
            return _envelope(status, reason, limits, snapshot(), **fields)
        try:
            if execution_contract:
                with Path(program).open("rb") as inp:
                    source,base,contract,contract_hash,pre=prepare_contract_bundle(inp.read(MAX_CONTRACT_BUNDLE+1),
                                                                                 limits,index_mib)
            elif capability:
                with Path(program).open("rb") as inp:
                    source,base=prepare_bundle(inp.read(MAX_BUNDLE+1))
            else:
                with Path(program).open("rb") as inp:
                    source = inp.read(SOURCE_LIMIT+1)
                base=Path(program).parent
            if len(source) > SOURCE_LIMIT:
                result = outcome("rejected","source_limit")
            elif meter is not None and not _supported_work(parse_source(source.decode("utf-8-sig"))):
                result = outcome("rejected","unsupported_work_meter")
            else:
                with index_budget(index_mib):
                    report = _execute(source, base, 1)
                blob = _bounded_report(report, limits["max_report_bytes"], sort_keys=capability)
                result = outcome("completed","finished")
                if capability:
                    result["capability_receipt"]=base.receipt(blob)
                if execution_contract:
                    result["contract_receipt"]=make_receipt(contract,contract_hash,report,pre)
        except ContractDenied as exc:
            result = outcome("rejected","contract_denied",denial=exc.code,
                             contract_stage=exc.stage,rule=exc.rule)
        except CapabilityDenied as exc:
            result = outcome("rejected","capability_denied",denial=exc.code)
        except WorkLimit as exc:
            result = outcome("interrupted","work_limit", next_charge=dict(kind=exc.kind, units=exc.requested))
        except _ReportLimit:
            result = outcome("interrupted","report_limit")
        except Exception as exc:
            # Never place partial results or arbitrary tracebacks in the envelope.
            result = outcome("failed","program_error", error_type=type(exc).__name__,
                             message=str(exc)[:512])
    # Only committed, fully encoded results contain a report. The parent reads
    # this private temporary file only once the worker has exited successfully.
    with Path(destination).open("xb") as out:
        prefix=json.dumps(result, ensure_ascii=True, separators=(",",":")).encode("utf-8")
        if result["status"]=="completed":
            out.write(prefix[:-1]+b',"report":')
            out.write(blob)
            out.write(b"}")
        else:
            out.write(prefix)


if __name__ == "__main__":
    _worker(sys.argv[1], sys.argv[2], json.loads(sys.argv[3]), int(sys.argv[4]),
            capability=len(sys.argv)==6 and sys.argv[5] in ("--capability","--contract"),
            execution_contract=len(sys.argv)==6 and sys.argv[5]=="--contract")
