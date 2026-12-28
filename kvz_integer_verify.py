"""Exact proof checker for bounded integer decisions; no search engine dependency."""
from fractions import Fraction
from math import prod
import json
import time

from kvz_capabilities import CapabilityDenied, _json, canonical, sha256
from kvz_optimize_verify import OptimizationDenied, require, _id, _number, Deadline, MAX_PLAN, MAX_PROOF, MAX_NODES

PLAN = "kivrenza.integer-optimization-plan/1"
CERTIFICATE = "kivrenza.integer-optimization-proof/1"


def _exact(value, nonnegative=False):
    q = _number(value, nonnegative)
    require(len(str(q)) <= 128, "normalized_exact_number_limit")
    return q


def normalise(spec):
    require(isinstance(spec, dict) and set(spec) == {"variables", "scenarios", "constraints", "budget", "limits"}, "invalid_integer_model")
    variables, scenarios, constraints = (spec[k] for k in ("variables", "scenarios", "constraints"))
    require(isinstance(variables, list) and 1 <= len(variables) <= 32, "variable_limit")
    require(isinstance(scenarios, list) and 1 <= len(scenarios) <= 16, "scenario_limit")
    require(isinstance(constraints, list) and len(constraints) <= 12, "constraint_limit")
    ss = {}
    for s in scenarios:
        require(isinstance(s, dict) and set(s) == {"id", "baseline", "weight", "floor", "require_positive"} and _id(s["id"]) and s["id"] not in ss and type(s["require_positive"]) is bool, "invalid_scenario")
        ss[s["id"]] = dict(id=s["id"], baseline=str(_exact(s["baseline"])), weight=str(_exact(s["weight"], True)), floor=str(_exact(s["floor"])), require_positive=s["require_positive"])
    require(sum(Fraction(s["weight"]) for s in ss.values()) == 1, "scenario_weights_must_sum_to_one")
    vs = {}
    for v in variables:
        require(isinstance(v, dict) and set(v) == {"id", "kind", "lower", "upper", "cost", "effects"} and _id(v["id"]) and v["id"] not in vs and v["kind"] in ("binary", "integer"), "invalid_variable")
        lo, hi = v["lower"], v["upper"]
        require(type(lo) is int and type(hi) is int and 0 <= lo <= hi <= (1 if v["kind"] == "binary" else 1000000), "invalid_integer_domain")
        require(isinstance(v["effects"], dict) and v["effects"].keys() == ss.keys(), "invalid_variable_effects")
        vs[v["id"]] = dict(id=v["id"], kind=v["kind"], lower=lo, upper=hi, cost=str(_exact(v["cost"], True)), effects={k: str(_exact(x)) for k, x in sorted(v["effects"].items())})
    cs = {}
    for c in constraints:
        require(isinstance(c, dict) and set(c) == {"id", "coefficients", "min", "max"} and _id(c["id"]) and c["id"] not in cs, "invalid_constraint")
        require(isinstance(c["coefficients"], dict) and c["coefficients"].keys() <= vs.keys(), "invalid_constraint_coefficients")
        coeff = {k: _exact(x) for k, x in c["coefficients"].items()}
        low, high = (None if c[k] is None else _exact(c[k]) for k in ("min", "max"))
        require((low is not None or high is not None) and (low is None or high is None or low <= high), "invalid_constraint_range")
        cs[c["id"]] = dict(id=c["id"], coefficients={k: str(x) for k, x in sorted(coeff.items()) if x}, min=None if low is None else str(low), max=None if high is None else str(high))
    limits = spec["limits"]
    require(isinstance(limits, dict) and set(limits) == {"timeout_ms", "max_nodes", "max_proof_bytes"}, "invalid_integer_limits")
    for key, cap in (("timeout_ms", 600000), ("max_nodes", MAX_NODES), ("max_proof_bytes", MAX_PROOF)):
        require(type(limits[key]) is int and 1 <= limits[key] <= cap, "invalid_integer_limits")
    return dict(variables=[vs[k] for k in sorted(vs)], scenarios=[ss[k] for k in sorted(ss)], constraints=[cs[k] for k in sorted(cs)], budget=str(_exact(spec["budget"], True)), limits=limits)


def seal_integer(spec):
    raw = canonical(dict(schema=PLAN, model=normalise(spec)))
    require(len(raw) <= MAX_PLAN, "integer_plan_limit")
    return raw


def approved(approval, trusted):
    require(type(approval) is bytes and 0 < len(approval) <= MAX_PLAN, "integer_plan_limit")
    require(isinstance(trusted, str) and sha256(approval) == trusted, "integer_approval_mismatch")
    try:
        obj = _json(approval)
        require(isinstance(obj, dict) and set(obj) == {"schema", "model"} and obj["schema"] == PLAN, "invalid_integer_plan")
        require(seal_integer(obj["model"]) == approval, "integer_plan_mismatch")
        return obj["model"]
    except (CapabilityDenied, ValueError, TypeError, RecursionError):
        raise OptimizationDenied("invalid_integer_plan") from None


def dot(a, b):
    return sum((x*y for x, y in zip(a, b)), Fraction(0))


def size(box):
    return prod(hi-lo+1 for lo, hi in box)


class ExactIntegerModel:
    def __init__(self, obj):
        variables, scenarios = obj["variables"], obj["scenarios"]
        self.names = tuple(v["id"] for v in variables)
        self.ids = tuple(s["id"] for s in scenarios)
        self.initial = tuple((v["lower"], v["upper"]) for v in variables)
        self.costs = tuple(Fraction(v["cost"]) for v in variables)
        self.weights = tuple(Fraction(s["weight"]) for s in scenarios)
        self.floors = tuple(Fraction(s["floor"]) for s in scenarios)
        self.positive = tuple(s["require_positive"] for s in scenarios)
        baselines = tuple(Fraction(s["baseline"]) for s in scenarios)
        gains = tuple(tuple(Fraction(v["effects"][k]) for v in variables) for k in self.ids)
        self.gains = gains + (tuple(dot(self.weights, col) for col in zip(*gains)),)
        self.baselines = baselines + (dot(self.weights, baselines),)
        rows = [("budget", self.costs, Fraction(obj["budget"]))]
        for c in obj["constraints"]:
            a = tuple(Fraction(c["coefficients"].get(k, "0")) for k in self.names)
            if c["max"] is not None:
                rows.append(("constraint:"+c["id"]+":upper", a, Fraction(c["max"])))
            if c["min"] is not None:
                rows.append(("constraint:"+c["id"]+":lower", tuple(-x for x in a), -Fraction(c["min"])))
        self.rows = rows
        # Precompute gain/resource orders for signed coordinate movements.
        self.orders = []
        for _, a, _ in rows:
            per_gain = []
            for g in self.gains:
                directed = tuple(x if y >= 0 else -x for x, y in zip(g, a))
                order = tuple(sorted((i for i, x in enumerate(directed) if x > 0), key=lambda i: (a[i] != 0, -directed[i]/abs(a[i]) if a[i] else 0, i)))
                per_gain.append((directed, order))
            self.orders.append(per_gain)

    def resource_states(self, box):
        states = []
        for name, a, cap in self.rows:
            corner = tuple(lo if x >= 0 else hi for x, (lo, hi) in zip(a, box))
            minimum = dot(a, corner)
            if minimum > cap:
                return name, []
            states.append((corner, cap-minimum))
        return None, states

    def bounds(self, box, states):
        widths = tuple(hi-lo for lo, hi in box)
        upper = []
        for j, g in enumerate(self.gains):
            best = self.baselines[j]+dot(g, tuple(hi if x > 0 else lo for x, (lo, hi) in zip(g, box)))
            for r, ((_, a, _), (corner, remaining)) in enumerate(zip(self.rows, states)):
                value = self.baselines[j]+dot(g, corner)
                directed, order = self.orders[r][j]
                for i in order:
                    if not widths[i]:
                        continue
                    consumption = abs(a[i])
                    quantity = min(widths[i], remaining/consumption) if consumption else widths[i]
                    value += quantity*directed[i]
                    remaining -= quantity*consumption
                best = min(best, value)
            upper.append(best)
        lo = tuple(x for x, _ in box)
        cost = dot(self.costs, lo)
        margins, expected = tuple(upper[:-1]), upper[-1]
        score = (min(margins), expected, -cost, tuple(-x for x in lo))
        payload = dict(scenario_upper=dict(zip(self.ids, map(str, margins))), maximin_upper=str(min(margins)), expected_upper=str(expected), cost_lower=str(cost), quantities_lower=dict(zip(self.names, lo)))
        return margins, score, payload

    def floor_failure(self, margins):
        return next((i for i, x in enumerate(margins) if x < self.floors[i] or self.positive[i] and x <= 0), None)

    def feasible(self, x):
        return all(lo <= v <= hi for v, (lo, hi) in zip(x, self.initial)) and all(dot(a, x) <= cap for _, a, cap in self.rows) and self.floor_failure(self.margins(x)) is None

    def margins(self, x):
        return tuple(b+dot(g, x) for b, g in zip(self.baselines[:-1], self.gains[:-1]))

    def score(self, x):
        m = self.margins(x)
        return min(m), dot(self.weights, m), -dot(self.costs, x), tuple(-v for v in x)

    def witness(self, x):
        m = self.margins(x)
        return dict(values=dict(zip(self.names, x)), cost=str(dot(self.costs, x)), margins=dict(zip(self.ids, map(str, m))), maximin=str(min(m)), expected_margin=str(dot(self.weights, m)))

    def read_winner(self, witness):
        require(isinstance(witness, dict) and isinstance(witness.get("values"), dict) and witness["values"].keys() == set(self.names), "invalid_integer_winner")
        x = tuple(witness["values"][k] for k in self.names)
        require(all(type(v) is int for v in x) and self.feasible(x) and canonical(self.witness(x)) == canonical(witness), "invalid_integer_winner")
        return x

    def children(self, box, node):
        require(set(node) == {"kind", "variable", "cut", "first"} and node["variable"] in self.names and type(node["cut"]) is int and node["first"] in ("lower", "upper"), "invalid_integer_split")
        i = self.names.index(node["variable"])
        lo, hi = box[i]
        cut = node["cut"]
        require(lo <= cut < hi, "invalid_integer_split")
        low = box[:i]+((lo, cut),)+box[i+1:]
        high = box[:i]+((cut+1, hi),)+box[i+1:]
        return (low, high) if node["first"] == "lower" else (high, low)


def summary(model, counts, coverage, nodes):
    return dict(assignments=size(model.initial), tree_nodes=nodes, terminal_nodes=sum(counts.values()), explicit_leaves=counts["leaf"], counts=counts, covered_assignments=coverage, pruned_assignments=size(model.initial)-coverage["leaf"])


def counters():
    return dict.fromkeys(("resource", "floor", "objective", "leaf"), 0)


def verify_integer(certificate, approval, *, trusted_sha256, cancel_event=None):
    start = time.monotonic()
    obj = approved(approval, trusted_sha256)
    limits = obj["limits"]
    deadline = Deadline(start, limits["timeout_ms"], cancel_event)
    require(type(certificate) is bytes and 0 < len(certificate) <= limits["max_proof_bytes"], "integer_proof_limit")
    deadline.check()
    try:
        cert = _json(certificate)
        require(canonical(cert) == certificate, "invalid_integer_proof")
    except (CapabilityDenied, ValueError, TypeError, RecursionError):
        raise OptimizationDenied("invalid_integer_proof") from None
    require(isinstance(cert, dict) and set(cert) == {"schema", "model_sha256", "status", "winner", "proof", "summary"} and cert["schema"] == CERTIFICATE and cert["model_sha256"] == trusted_sha256, "invalid_integer_proof")
    model = ExactIntegerModel(obj)
    winner = cert["winner"]
    require(cert["status"] == ("optimal" if winner is not None else "infeasible"), "invalid_integer_status")
    incumbent = None if winner is None else model.read_winner(winner)
    best = None if incumbent is None else model.score(incumbent)
    proof = cert["proof"]
    require(isinstance(proof, list) and 1 <= len(proof) <= limits["max_nodes"], "integer_node_limit")
    stack = [model.initial]
    counts, coverage = counters(), counters()
    for node in proof:
        deadline.check()
        require(stack and isinstance(node, dict) and isinstance(node.get("kind"), str), "invalid_integer_partition")
        box = stack.pop()
        kind = node["kind"]
        if kind == "split":
            stack.extend(reversed(model.children(box, node)))
            continue
        require(kind in counts, "invalid_integer_node")
        failure, states = model.resource_states(box)
        if kind == "resource":
            require(set(node) == {"kind", "row"} and failure is not None and node["row"] == failure, "invalid_resource_bound")
        elif kind == "floor":
            require(set(node) == {"kind", "scenario", "upper"} and failure is None, "invalid_integer_floor")
            upper, _, _ = model.bounds(box, states)
            j = model.floor_failure(upper)
            require(j is not None and node["scenario"] == model.ids[j] and node["upper"] == str(upper[j]), "invalid_integer_floor")
        elif kind == "objective":
            require(set(node) == {"kind", "bound"} and best is not None and failure is None, "invalid_integer_objective")
            _, bound, payload = model.bounds(box, states)
            require(bound <= best and canonical(node["bound"]) == canonical(payload), "invalid_integer_objective")
        else:
            require(set(node) == {"kind"} and size(box) == 1, "invalid_integer_leaf")
            x = tuple(lo for lo, _ in box)
            require(not model.feasible(x) or best is not None and model.score(x) <= best, "integer_leaf_beats_winner")
        counts[kind] += 1
        coverage[kind] += size(box)
    require(not stack and sum(coverage.values()) == size(model.initial), "invalid_integer_partition")
    result = summary(model, counts, coverage, len(proof))
    require(canonical(result) == canonical(cert["summary"]), "invalid_integer_summary")
    deadline.check()
    return dict(verified=True, status=cert["status"], certificate_sha256=sha256(certificate), winner=winner, summary=result)


def main():
    import argparse
    from pathlib import Path
    from kvz_capabilities import _read
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("approval", type=Path)
    p.add_argument("certificate", type=Path)
    p.add_argument("--trust-sha256", required=True)
    args = p.parse_args()
    try:
        print(json.dumps(verify_integer(_read(args.certificate, MAX_PROOF), _read(args.approval, MAX_PLAN), trusted_sha256=args.trust_sha256), indent=2))
    except (OptimizationDenied, CapabilityDenied, ValueError, OSError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
