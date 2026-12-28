"""Plan when to stop measuring under a worst-regret limit."""
from dataclasses import replace
import json

from kvz_adaptive_verify import reading_bounds
from kvz_capabilities import CapabilityDenied, canonical
from kvz_integer_verify import OptimizationDenied, require
from kvz_precision import restrict, violations
from kvz_region_geometry import center, member, satisfied, sub, value
from kvz_regions_verify import Meter
from kvz_sequential_verify import (Span, complement, execute, inputs, parser, plan,
                                   problem, stopping, union)


def included(q, candidate, reason, target, face):
    """Does the projected endpoint contain an actual violation?"""
    mid = center(face)
    if "requirement" in reason:
        return not satisfied(candidate.requirements[reason["requirement"]], mid)
    cell = q.cells[reason["cell"]]
    gap = sub(cell.optimum, candidate.lines[reason["scenario"]])
    return member(cell.vertices, mid) and value(gap, mid) > target


def project(q, target, errors):
    pieces = list(restrict(q))
    safe = {0:[], 1:[]}
    fixed = False
    for candidate in q.candidates:
        forbidden = [[], []]
        for vertices, reason in violations(q, candidate, target, pieces):
            q.meter.charge(len(vertices))
            for i, (under, over) in enumerate(errors):
                lo = min(v[i] for v in vertices)
                hi = max(v[i] for v in vertices)
                # Strict requirements and open map boundaries can leave
                # an isolated safe reading between two open bad ranges.
                lc = included(q, candidate, reason, target, [v for v in vertices if v[i] == lo])
                hc = included(q, candidate, reason, target, [v for v in vertices if v[i] == hi])
                forbidden[i].append(Span(lo-under, hi+over, lc, hc))
        if not forbidden[0]:
            fixed = True
        for i in (0,1):
            domain = Span(*reading_bounds(q, i, errors[i]))
            safe[i].extend(complement(domain, forbidden[i]))
    return fixed, {i:union(safe[i]) for i in (0,1)}


def solve_sequential(approval, regions, *, trusted_sha256, max_regret, first="auto",
                     lower=("0","0"), upper=("1","1"), x_error=("0","0"), y_error=("0","0"),
                     cancel_event=None):
    q, header, target, errors = problem(approval, regions, trusted_sha256, max_regret, lower,
                                        upper, first, x_error, y_error, cancel_event)
    # Match region construction: search and independent verification each
    # include map validation in their work cap and share a single deadline.
    search_meter = Meter(q.meter.limits, q.meter.deadline)
    search_meter.charge(q.meter.work)
    fixed, spans = project(replace(q, meter=search_meter), target, errors)
    checked = stopping(q, target, errors, (0,1))
    require(checked == (fixed, spans), "sequential_projection_disagreement")
    result = plan(q, first, errors, fixed, spans)
    execute(q, target, errors, result, spans, None, None)
    raw = canonical(dict(**header, result=result))
    require(len(raw) <= q.meter.limits["max_proof_bytes"], "sequential_proof_limit")
    q.meter.deadline.check()
    return raw


def main():
    p = parser(__doc__, False)
    args = p.parse_args()
    try:
        raw = solve_sequential(**inputs(args))
        with args.out.open("xb") as f:
            f.write(raw)
        print(json.dumps(json.loads(raw)["result"], indent=2))
    except (OptimizationDenied, CapabilityDenied, ValueError, OSError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
