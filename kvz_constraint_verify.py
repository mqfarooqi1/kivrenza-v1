"""Independent checker for interval propagation and irreducible conflict proofs."""
from math import floor, ceil
import json
import time

from kvz_capabilities import CapabilityDenied, _json, canonical, sha256
from kvz_integer_verify import (approved, ExactIntegerModel, dot, size, Deadline,
    OptimizationDenied, require, MAX_PLAN, MAX_PROOF)

CERTIFICATE = "kivrenza.constraint-intelligence-proof/1"


class ConstraintModel(ExactIntegerModel):
    """Represent each approved inequality, including scenario floors, as a row."""
    def __init__(self, obj):
        super().__init__(obj)
        self.rules = {name: (a, cap, False) for name, a, cap in self.rows}
        for j, name in enumerate(self.ids):
            a = tuple(-x for x in self.gains[j])
            self.rules["floor:"+name] = (a, self.baselines[j]-self.floors[j], False)
            if self.positive[j]:
                self.rules["positive:"+name] = (a, self.baselines[j], True)

    def minimum(self, box, name):
        a, cap, strict = self.rules[name]
        corner = tuple(lo if v >= 0 else hi for v, (lo, hi) in zip(a, box))
        return dot(a, corner), corner

    def contradiction(self, box, name):
        _, cap, strict = self.rules[name]
        minimum, _ = self.minimum(box, name)
        return minimum >= cap if strict else minimum > cap

    def tightened(self, box, name, i):
        """Largest necessary bound from the row's minimum other consumption."""
        a, cap, strict = self.rules[name]
        lo, hi = box[i]
        if a[i] == 0:
            return lo, hi
        minimum, corner = self.minimum(box, name)
        q = (cap-minimum+a[i]*corner[i])/a[i]
        if a[i] > 0:
            hi = min(hi, ceil(q)-1 if strict else floor(q))
        else:
            lo = max(lo, floor(q)+1 if strict else ceil(q))
        return lo, hi

    def holds(self, name, x):
        a, cap, strict = self.rules[name]
        q = dot(a, x)
        return q < cap if strict else q <= cap

    def vector(self, obj):
        require(isinstance(obj, dict) and obj.keys() == set(self.names), "invalid_conflict_witness")
        x = tuple(obj[k] for k in self.names)
        require(all(type(v) is int and lo <= v <= hi for v, (lo, hi) in zip(x, self.initial)), "invalid_conflict_witness")
        return x

    def tighten_box(self, box, node, active):
        require(set(node) == {"kind", "row", "variable", "lower", "upper"}
                and isinstance(node["row"], str) and node["row"] in active
                and node["variable"] in self.names and type(node["lower"]) is int
                and type(node["upper"]) is int, "invalid_propagation")
        i = self.names.index(node["variable"])
        old = box[i]
        new = self.tightened(box, node["row"], i)
        require(new == (node["lower"], node["upper"]) and old != new and
                old[0] <= new[0] <= new[1] <= old[1], "invalid_propagation")
        return box[:i]+(new,)+box[i+1:]


def counts():
    return dict.fromkeys(("split", "tighten", "conflict", "objective", "leaf"), 0)


def summary(model, nodes, covered):
    total = size(model.initial)
    return dict(assignments=total, proof_nodes=sum(nodes.values()), nodes=nodes,
                coverage=covered, explicit_leaves=nodes["leaf"],
                excluded_by_propagation=covered["tighten"],
                pruned_assignments=total-covered["leaf"])


def verify_constraints(raw, approval, *, trusted_sha256, cancel_event=None):
    """Reconstruct boxes and check every exclusive conflict witness, never search."""
    start = time.monotonic()
    obj = approved(approval, trusted_sha256)
    limits = obj["limits"]
    deadline = Deadline(start, limits["timeout_ms"], cancel_event)
    require(type(raw) is bytes and 0 < len(raw) <= limits["max_proof_bytes"], "constraint_proof_limit")
    deadline.check()
    try:
        cert = _json(raw)
        require(canonical(cert) == raw, "invalid_constraint_proof")
    except (CapabilityDenied, ValueError, TypeError, RecursionError):
        raise OptimizationDenied("invalid_constraint_proof") from None
    require(isinstance(cert, dict) and set(cert) == {"schema","model_sha256","status","winner","core","proof","summary"}
            and cert["schema"] == CERTIFICATE and cert["model_sha256"] == trusted_sha256, "invalid_constraint_proof")
    model = ConstraintModel(obj)
    core = cert["core"]
    if cert["status"] == "optimal":
        require(core is None and cert["winner"] is not None, "invalid_constraint_status")
        winner = model.read_winner(cert["winner"])
        best = model.score(winner)
        active = set(model.rules)
    elif cert["status"] == "infeasible":
        require(cert["winner"] is None and isinstance(core, dict) and set(core) == {"rows","removal_witnesses"}, "invalid_conflict_core")
        rows = core["rows"]
        witnesses = core["removal_witnesses"]
        require(isinstance(rows, list) and rows and all(isinstance(k, str) and k in model.rules for k in rows)
                and rows == sorted(set(rows)) and isinstance(witnesses, dict) and witnesses.keys() == set(rows), "invalid_conflict_core")
        active = set(rows)
        best = None
        for name, witness in witnesses.items():
            deadline.check()
            x = model.vector(witness)
            require(not model.holds(name, x) and all(model.holds(k, x) for k in active-{name}), "invalid_conflict_witness")
    else:
        raise OptimizationDenied("invalid_constraint_status")
    proof = cert["proof"]
    require(isinstance(proof, list) and 1 <= len(proof) <= limits["max_nodes"], "constraint_node_limit")
    stack = [model.initial]
    nodes, covered = counts(), counts()
    for node in proof:
        deadline.check()
        require(stack and isinstance(node, dict) and isinstance(node.get("kind"), str) and node["kind"] in nodes, "invalid_constraint_partition")
        box = stack.pop()
        kind = node["kind"]
        nodes[kind] += 1
        if kind == "split":
            stack.extend(reversed(model.children(box, node)))
        elif kind == "tighten":
            new = model.tighten_box(box, node, active)
            covered[kind] += size(box)-size(new)
            stack.append(new)
        else:
            if kind == "conflict":
                require(set(node) == {"kind","row"} and isinstance(node["row"], str) and node["row"] in active
                        and model.contradiction(box, node["row"]), "invalid_constraint_conflict")
            elif kind == "objective":
                require(best is not None and set(node) == {"kind","bound"}, "invalid_constraint_objective")
                failure, states = model.resource_states(box)
                require(failure is None, "invalid_constraint_objective")
                _, optimistic, payload = model.bounds(box, states)
                require(optimistic <= best and canonical(node["bound"]) == canonical(payload), "invalid_constraint_objective")
            else:
                require(best is not None and set(node) == {"kind"} and size(box) == 1, "invalid_constraint_leaf")
                x = tuple(lo for lo, _ in box)
                require(not model.feasible(x) or model.score(x) <= best, "constraint_leaf_beats_winner")
            covered[kind] += size(box)
    require(not stack and sum(covered.values()) == size(model.initial), "invalid_constraint_partition")
    stats = summary(model, nodes, covered)
    require(canonical(stats) == canonical(cert["summary"]), "invalid_constraint_summary")
    deadline.check()
    return dict(verified=True, status=cert["status"], certificate_sha256=sha256(raw),
                winner=cert["winner"], core=core, summary=stats)


def main():
    import argparse
    from pathlib import Path
    from kvz_capabilities import _read
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("approval", type=Path)
    p.add_argument("certificate", type=Path)
    p.add_argument("--trust-sha256", required=True)
    a = p.parse_args()
    try:
        print(json.dumps(verify_constraints(_read(a.certificate, MAX_PROOF), _read(a.approval, MAX_PLAN),
                                            trusted_sha256=a.trust_sha256), indent=2))
    except (OptimizationDenied, CapabilityDenied, ValueError, OSError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
