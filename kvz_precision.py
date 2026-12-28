"""Find the greatest measurement error consistent with a worst-regret target."""
from fractions import Fraction as F
import json

from kvz_capabilities import CapabilityDenied, canonical
from kvz_integer_verify import OptimizationDenied, require
from kvz_precision_verify import certify, exact_text, inputs, parser, problem
from kvz_region_geometry import center, clip, hull, member, neg, sub, value
from kvz_resilience_verify import encode


def restrict(q):
    for i, cell in enumerate(q.cells):
        q.meter.charge(len(q.box))
        vertices = cell.vertices
        for line, _ in q.box:
            vertices = clip(vertices, line)
        if cell.optimum is not None and vertices and member(cell.vertices, center(vertices)):
            yield i, vertices, cell.optimum


def violations(q, candidate, target, pieces):
    """Yield closures of nonempty sets where a candidate breaks its promise."""
    box = hull(q.corners)
    for i, (line, strict) in enumerate(candidate.requirements):
        q.meter.charge()
        minimum = min(value(line, v) for v in box)
        if minimum < 0 or (strict and minimum == 0):
            yield clip(box, neg(line)), dict(requirement=i)
    # A globally infeasible map cell is already covered by the candidate's
    # own requirements. In feasible cells, regret is a maximum of affine gaps.
    for i, vertices, optimum in pieces:
        for j, scenario in enumerate(candidate.lines):
            q.meter.charge()
            a, b, c = sub(optimum, scenario)
            excess = (a-target, b, c)
            if any(value(excess, v) > 0 for v in vertices):
                yield clip(vertices, excess), dict(cell=i, scenario=j)


def project(q, axes, target):
    if not q.candidates:
        return {}
    pieces = list(restrict(q))
    columns = [(name, "xy".index(name), side, sign)
               for name in axes for side, sign in (("left",1),("right",-1))]
    blocks = {(name,side): [] for name, _, side, _ in columns}
    for candidate in q.candidates:
        first = {}
        for vertices, reason in violations(q, candidate, target, pieces):
            q.meter.charge(len(vertices))
            for v in vertices:
                for name, i, side, sign in columns:
                    key = name, side
                    distance = sign*v[i]
                    if key not in first or distance < first[key][0]:
                        first[key] = (distance, v, reason)
        if not first:
            # One fixed allocation works throughout, regardless of the error.
            return {}
        for key, (_, v, reason) in first.items():
            blocks[key].append(dict(point=encode(v), **reason))

    evidence = {name:{} for name in axes}
    for name, i, side, sign in columns:
        records = blocks[name,side]
        # Maximise the safe prefix, minimise the safe suffix. Whether
        # equality is allowed is checked directly on the original map.
        limit = sign * max(sign*F(r["point"][i]) for r in records)
        evidence[name][side] = dict(limit=exact_text(limit), blocks=records)
    return evidence


def solve_precision(approval, regions, *, trusted_sha256, max_regret, lower=("0","0"),
                    upper=("1","1"), axis="auto", weights=("1","1"), cancel_event=None):
    q, header, axes, target, rates = problem(approval, regions, trusted_sha256, max_regret,
                                            lower, upper, axis, weights, cancel_event)
    evidence = project(q, axes, target)
    result = certify(q, axes, target, rates, evidence)
    raw = canonical(dict(**header, result=result, evidence=evidence))
    require(len(raw) <= q.meter.limits["max_proof_bytes"], "precision_proof_limit")
    q.meter.deadline.check()
    return raw


def main():
    p = parser(__doc__, False)
    args = p.parse_args()
    try:
        raw = solve_precision(**inputs(args))
        with args.out.open("xb") as f:
            f.write(raw)
        print(json.dumps(json.loads(raw)["result"], indent=2))
    except (OptimizationDenied, CapabilityDenied, ValueError, OSError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
