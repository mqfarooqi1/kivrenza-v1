"""Find one allocation minimising worst-case shortfall over a two-axis box."""
from fractions import Fraction as F
import json

from kvz_capabilities import CapabilityDenied, canonical
from kvz_integer_verify import OptimizationDenied, require
from kvz_region_geometry import center, clip, member, sub, value
from kvz_regret_verify import encode, exact_text, inputs, parser, prepare


def restricted(q):
    for i, cell in enumerate(q.cells):
        hull = cell.vertices
        for line, _ in q.box:
            q.meter.charge()
            hull = clip(hull, line)
        if hull and member(cell.vertices, center(hull)):
            yield i, hull


def exclusion(q, candidate):
    for j, (line, strict) in enumerate(candidate.requirements):
        for k, point in enumerate(q.corners):
            q.meter.charge()
            v = value(line, point)
            if v < 0 or (strict and v == 0):
                return dict(corner=k, requirement=j)


def worst(q, candidate, pieces):
    best = None
    for i, hull in pieces:
        cell = q.cells[i]
        require(cell.optimum is not None, "regret_feasibility_invariant")
        # The shortfall is the maximum of affine differences. For each
        # difference, test the entire maximising face via its vertex mean.
        for j, line in enumerate(candidate.lines):
            q.meter.charge(len(hull))
            difference = sub(cell.optimum, line)
            scores = [value(difference, p) for p in hull]
            radius = max(scores)
            if best and radius < best[0]:
                continue
            limit = center([p for p, score in zip(hull, scores) if score == radius])
            attained = member(cell.vertices, limit)
            if best is None or (radius, attained) > best[:2]:
                best = radius, attained, i, j, limit, hull
    return best


def solve_regret(approval, regions, *, trusted_sha256, lower=("0", "0"),
                 upper=("1", "1"), tolerance="1/1000", cancel_event=None):
    q = prepare(approval, regions, trusted_sha256, lower, upper, tolerance, cancel_event)
    pieces = list(restricted(q))
    require(pieces, "empty_regret_partition")
    evidence = []
    winner = None
    for n, candidate in enumerate(q.candidates):
        q.meter.charge()
        failure = exclusion(q, candidate)
        if failure:
            evidence.append(failure)
            continue
        record = worst(q, candidate, pieces)
        radius, _, i, j, limit, _ = record
        evidence.append(dict(cell=i, scenario=j, limit=encode(limit)))
        # Reserve the checker's reachability checks for this lower bound.
        q.meter.charge(4)
        key = -radius, candidate.rank
        if winner is None or key > winner[0]:
            winner = key, n, record

    result = dict(status="no_common_decision")
    if winner is not None:
        _, n, (radius, attained, i, j, limit, hull) = winner
        chosen, cell = q.candidates[n], q.cells[i]
        q.meter.charge((5*len(q.cells) + 2)*len(chosen.lines))
        witness = limit
        if not attained:
            interior = center(hull)
            difference = sub(cell.optimum, chosen.lines[j])
            loss = radius - value(difference, interior)
            require(loss > 0, "regret_limit_invariant")
            step = min(F(1), q.tolerance / (2*loss))
            witness = tuple(x + step*(y-x) for x, y in zip(limit, interior))
        actual = value(cell.optimum, witness) - min(value(line, witness) for line in chosen.lines)
        require(member(cell.vertices, witness) and
                (actual == radius if attained else 0 < radius-actual <= q.tolerance),
                "regret_witness_invariant")
        result = dict(status="maximum" if attained else "supremum", candidate=n,
                      values=dict(zip(q.model.names, chosen.x)), worst_regret=exact_text(radius),
                      cell=i, limit=encode(limit), witness=encode(witness),
                      witness_optimum=cell.decision, witness_regret=exact_text(actual))
    raw = canonical(dict(**q.header, result=result, evidence=evidence))
    require(len(raw) <= q.meter.limits["max_proof_bytes"], "regret_proof_limit")
    q.meter.deadline.check()
    return raw


def main():
    p = parser(__doc__, False)
    args = p.parse_args()
    try:
        raw = solve_regret(**inputs(args))
        with args.out.open("xb") as f:
            f.write(raw)
        print(json.dumps(json.loads(raw)["result"], indent=2))
    except (OptimizationDenied, CapabilityDenied, ValueError, OSError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
