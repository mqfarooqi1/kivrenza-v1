"""Exact interval propagation, optimization, and deletion-minimal conflict diagnosis."""
import argparse
import json
from pathlib import Path
import time

from kvz_capabilities import CapabilityDenied, _json, _read, canonical, sha256
from kvz_integer_verify import seal_integer
from kvz_constraint_verify import (CERTIFICATE, ConstraintModel, counts, summary, size,
    approved, Deadline, OptimizationDenied, require, verify_constraints, MAX_PLAN, MAX_PROOF)


class Search:
    def __init__(self, model, limits, deadline):
        self.model, self.limits, self.deadline = model, limits, deadline
        self.visited = 0

    def run(self, active, optimize):
        """If optimize=False, return the first feasible witness or a complete unsat proof."""
        model = self.model
        active = sorted(active)
        proof, stack = [], [model.initial]
        nodes, covered = counts(), counts()
        winner = best = None
        used = set()
        byte_count = 0
        while stack:
            self.deadline.check()
            self.visited += 1
            require(self.visited <= self.limits["max_nodes"], "constraint_node_limit")
            box = stack.pop()
            contradiction = next((r for r in active if model.contradiction(box, r)), None)
            if contradiction is not None:
                node = dict(kind="conflict", row=contradiction)
                used.add(contradiction)
                covered["conflict"] += size(box)
            else:
                node = None
                for row in active:
                    for i, old in enumerate(box):
                        if old[0] == old[1]:
                            continue
                        lo, hi = model.tightened(box, row, i)
                        if (lo, hi) != old:
                            node = dict(kind="tighten", row=row, variable=model.names[i], lower=lo, upper=hi)
                            new = model.tighten_box(box, node, active)
                            covered["tighten"] += size(box)-size(new)
                            stack.append(new)
                            used.add(row)
                            break
                    if node is not None:
                        break
                if node is None:
                    if best is not None and optimize:
                        failure, states = model.resource_states(box)
                        require(failure is None, "constraint_resource_invariant")
                        _, optimistic, payload = model.bounds(box, states)
                        if optimistic <= best:
                            node = dict(kind="objective", bound=payload)
                            covered["objective"] += size(box)
                    if node is None and size(box) == 1:
                        x = tuple(lo for lo, _ in box)
                        require(all(model.holds(k, x) for k in active), "constraint_leaf_invariant")
                        if not optimize:
                            return x, None, None, None
                        if best is None or model.score(x) > best:
                            winner, best = x, model.score(x)
                        node = dict(kind="leaf")
                        covered["leaf"] += 1
                    if node is None:
                        i = next(i for i, (lo, hi) in enumerate(box) if lo < hi)
                        lo, hi = box[i]
                        # Prefer a smaller-first domain when seeking feasibility;
                        # optimization follows the expected objective's sign.
                        first = "upper" if optimize and model.gains[-1][i] > 0 else "lower"
                        node = dict(kind="split", variable=model.names[i], cut=(lo+hi)//2, first=first)
                        stack.extend(reversed(model.children(box, node)))
            nodes[node["kind"]] += 1
            byte_count += len(canonical(node))
            require(byte_count <= self.limits["max_proof_bytes"], "constraint_proof_limit")
            proof.append(node)
        require(sum(covered.values()) == size(model.initial), "constraint_partition_invariant")
        return winner, proof, summary(model, nodes, covered), used


def solve_constraints(approval, *, trusted_sha256, cancel_event=None):
    start = time.monotonic()
    obj = approved(approval, trusted_sha256)
    limits = obj["limits"]
    deadline = Deadline(start, limits["timeout_ms"], cancel_event)
    model = ConstraintModel(obj)
    search = Search(model, limits, deadline)
    winner, proof, stats, used = search.run(model.rules, optimize=True)
    core = None
    if winner is None:
        # Every recorded tightening/conflict in the unsat proof uses only
        # these rows; dropping any unused row preserves this proof.
        active = set(used)
        witnesses = {}
        for row in sorted(used):
            if row not in active:
                continue
            candidate, trial_proof, trial_stats, trial_used = search.run(active-{row}, optimize=False)
            if candidate is None:
                active = set(trial_used)
                proof, stats = trial_proof, trial_stats
            else:
                # A witness stays valid when later constraints are removed.
                witnesses[row] = dict(zip(model.names, candidate))
        require(active and active <= witnesses.keys(), "constraint_core_invariant")
        core = dict(rows=sorted(active), removal_witnesses={k:witnesses[k] for k in sorted(active)})
    raw = canonical(dict(schema=CERTIFICATE, model_sha256=trusted_sha256,
        status="optimal" if winner is not None else "infeasible",
        winner=model.witness(winner) if winner is not None else None, core=core, proof=proof, summary=stats))
    require(len(raw) <= limits["max_proof_bytes"], "constraint_proof_limit")
    deadline.check()
    return raw


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("seal")
    s.add_argument("model", type=Path); s.add_argument("--out", type=Path, required=True)
    for command in ("solve", "verify"):
        s = sub.add_parser(command); s.add_argument("approval", type=Path)
        s.add_argument("--trust-sha256", required=True)
        if command == "solve": s.add_argument("--out", type=Path, required=True)
        else: s.add_argument("certificate", type=Path)
    a = p.parse_args()
    try:
        if a.command == "seal":
            raw = seal_integer(_json(_read(a.model, MAX_PLAN)))
            result = dict(model_sha256=sha256(raw))
        elif a.command == "solve":
            raw = solve_constraints(_read(a.approval, MAX_PLAN), trusted_sha256=a.trust_sha256)
            c = json.loads(raw)
            result = dict(certificate_sha256=sha256(raw), status=c["status"], winner=c["winner"], core=c["core"], summary=c["summary"])
        else:
            result = verify_constraints(_read(a.certificate, MAX_PROOF), _read(a.approval, MAX_PLAN), trusted_sha256=a.trust_sha256)
        if a.command != "verify":
            with a.out.open("xb") as f: f.write(raw)
        print(json.dumps(result, indent=2))
    except (OptimizationDenied, CapabilityDenied, ValueError, OSError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
