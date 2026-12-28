"""Proof-producing exact bounded integer decision search."""
import argparse
import json
from pathlib import Path
import time

from kvz_capabilities import CapabilityDenied, _json, _read, canonical, sha256
from kvz_integer_verify import (OptimizationDenied, require, Deadline, MAX_PLAN, MAX_PROOF, CERTIFICATE, approved, seal_integer, verify_integer, ExactIntegerModel, size, summary, counters)


def solve_integer(approval, *, trusted_sha256, cancel_event=None):
    start = time.monotonic()
    obj = approved(approval, trusted_sha256)
    limits = obj["limits"]
    deadline = Deadline(start, limits["timeout_ms"], cancel_event)
    model = ExactIntegerModel(obj)
    stack = [model.initial]
    proof = []
    counts, coverage = counters(), counters()
    incumbent = best = None
    proof_bytes = 0
    while stack:
        deadline.check()
        require(len(proof) < limits["max_nodes"], "integer_node_limit")
        box = stack.pop()
        failure, states = model.resource_states(box)
        if failure is not None:
            node = dict(kind="resource", row=failure)
        else:
            upper, bound, payload = model.bounds(box, states)
            j = model.floor_failure(upper)
            if j is not None:
                node = dict(kind="floor", scenario=model.ids[j], upper=str(upper[j]))
            elif best is not None and bound <= best:
                node = dict(kind="objective", bound=payload)
            elif size(box) == 1:
                x = tuple(lo for lo, _ in box)
                if model.feasible(x) and (best is None or model.score(x) > best):
                    incumbent, best = x, model.score(x)
                node = dict(kind="leaf")
            else:
                i = next(i for i, (lo, hi) in enumerate(box) if lo < hi)
                lo, hi = box[i]
                node = dict(kind="split", variable=model.names[i], cut=(lo+hi)//2, first="upper" if model.gains[-1][i] > 0 else "lower")
                stack.extend(reversed(model.children(box, node)))
        if node["kind"] != "split":
            counts[node["kind"]] += 1
            coverage[node["kind"]] += size(box)
        proof_bytes += len(canonical(node))
        require(proof_bytes <= limits["max_proof_bytes"], "integer_proof_limit")
        proof.append(node)
    require(sum(coverage.values()) == size(model.initial), "integer_partition_invariant")
    raw = canonical(dict(schema=CERTIFICATE, model_sha256=trusted_sha256, status="optimal" if incumbent is not None else "infeasible", winner=None if incumbent is None else model.witness(incumbent), proof=proof, summary=summary(model, counts, coverage, len(proof))))
    require(len(raw) <= limits["max_proof_bytes"], "integer_proof_limit")
    deadline.check()
    return raw


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("seal")
    s.add_argument("model", type=Path)
    s.add_argument("--out", type=Path, required=True)
    for command in ("solve", "verify"):
        s = sub.add_parser(command)
        s.add_argument("approval", type=Path)
        s.add_argument("--trust-sha256", required=True)
        if command == "solve":
            s.add_argument("--out", type=Path, required=True)
        else:
            s.add_argument("certificate", type=Path)
    args = p.parse_args()
    try:
        if args.command == "seal":
            raw = seal_integer(_json(_read(args.model, MAX_PLAN)))
            result = dict(model_sha256=sha256(raw))
        elif args.command == "solve":
            raw = solve_integer(_read(args.approval, MAX_PLAN), trusted_sha256=args.trust_sha256)
            cert = json.loads(raw)
            result = dict(certificate_sha256=sha256(raw), status=cert["status"], winner=cert["winner"], summary=cert["summary"])
        else:
            result = verify_integer(_read(args.certificate, MAX_PROOF), _read(args.approval, MAX_PLAN), trusted_sha256=args.trust_sha256)
        if args.command != "verify":
            with args.out.open("xb") as f:
                f.write(raw)
        print(json.dumps(result, indent=2))
    except (OptimizationDenied, CapabilityDenied, ValueError, OSError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
