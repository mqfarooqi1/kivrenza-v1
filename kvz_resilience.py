"""Find the least weighted change that overturns a certified decision."""
from fractions import Fraction as F
import json

from kvz_capabilities import CapabilityDenied, canonical
from kvz_region_geometry import center, member, value
from kvz_resilience_verify import (OptimizationDenied, encode, exact_text, inputs,
                                   outcome, parser, prepare, require)


def interpolate(a, b, t):
    return tuple(x + t*(y-x) for x, y in zip(a, b))


def kinks(query):
    """Lines through the query where the piecewise linear norm changes slope."""
    x, y = query.origin
    if query.metric == "l1":
        return ((-x, 1, 0), (-y, 0, 1))
    wx, wy = query.weights
    return tuple((-wx*x - s*wy*y, wx, s*wy) for s in (-1, 1))


def project(cell, query, meter):
    # Each target excludes the origin from its relative interior. A closest
    # point on a polygon closure therefore lies on an edge. On each edge
    # the norm is affine between its intersections with the kink lines.
    candidates = set(cell)
    lines = kinks(query)
    if len(cell) > 1:
        edges = [(cell[0], cell[1])] if len(cell) == 2 else zip(cell, cell[1:]+cell[:1])
        for a, b in edges:
            meter.charge()
            for line in lines:
                u, v = value(line, a), value(line, b)
                if u*v < 0:
                    candidates.add(interpolate(a, b, u/(u-v)))
    distances = [(query.distance(p), p) for p in candidates]
    radius = min(d for d, _ in distances)
    # A whole edge may minimise the norm while both endpoints belong to
    # other cells. Its midpoint is a genuine interior minimiser.
    limit = center([p for d, p in distances if d == radius])
    return radius, not member(cell, limit), limit


def solve_resilience(approval, regions, *, trusted_sha256, origin, weights=("1", "1"),
                     metric="l1", target="any", tolerance="1/1000", cancel_event=None):
    query, cells, targets, header, meter = prepare(
        approval, regions, trusted_sha256, origin, weights, metric, target, tolerance, cancel_event)
    result = dict(status="unreachable")
    if targets:
        def candidate(i):
            # Reserve the verifier's four halfspace checks per target.
            meter.charge(4)
            distance, is_open, point = project(cells[i][0], query, meter)
            return distance, is_open, point, i

        # Prefer an attained minimum over any equal open threshold.
        radius, is_open, limit, i = min(map(candidate, targets))
        cell, decision = cells[i]
        witness = limit
        if is_open:
            interior = center(cell)
            gap = query.distance(interior) - radius
            require(gap > 0, "resilience_projection_invariant")
            step = min(F(1), query.tolerance / (2*gap))
            witness = interpolate(limit, interior, step)
        distance = query.distance(witness)
        require(member(cell, witness) and query.distance(limit) == radius
                and (radius < distance <= radius + query.tolerance if is_open else distance == radius),
                "resilience_witness_invariant")
        result = dict(status="infimum" if is_open else "minimum",
                      radius=exact_text(radius), target_cell=i, limit=encode(limit),
                      limit_decision=outcome(cells, limit, meter), witness=encode(witness),
                      witness_distance=exact_text(distance), witness_decision=decision)
    raw = canonical(dict(**header, result=result))
    require(len(raw) <= meter.limits["max_proof_bytes"], "resilience_proof_limit")
    meter.deadline.check()
    return raw


def main():
    p = parser(__doc__, False)
    args = p.parse_args()
    try:
        raw = solve_resilience(**inputs(args))
        with args.out.open("xb") as f:
            f.write(raw)
        print(json.dumps(json.loads(raw), indent=2))
    except (OptimizationDenied, CapabilityDenied, ValueError, OSError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
