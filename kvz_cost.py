"""Minimise worst-profile mean measurement cost at a fixed regret target."""
from dataclasses import replace
from fractions import Fraction as F
import json

from kvz_capabilities import CapabilityDenied, canonical
from kvz_cost_verify import (certify, costs_for_profiles, dispatch, inputs, parser,
                             plan, replay, request, score)
from kvz_integer_verify import OptimizationDenied, require
from kvz_regions_verify import Meter
from kvz_sequential import project


def optimal_share(lines, mode):
    if mode == "single":
        return F(score(lines,F(1)) < score(lines,F(0)))
    # Build the upper envelope in order of increasing slope. Each
    # retained line takes over at a strictly increasing breakpoint.
    highest = {}
    for b,m in lines.values():
        highest[m] = max(highest.get(m,b), b)
    envelope = []
    for m,b in sorted(highest.items()):
        start = None
        while envelope:
            old_m, old_b, old_start = envelope[-1]
            start = (old_b-b)/(m-old_m)
            if old_start is None or start > old_start:
                break
            envelope.pop()
        envelope.append((m,b,start))
    for m,_,start in envelope:
        if m >= 0:
            return min(F(1),max(F(0),start or F(0)))
    return F(1)


def solve_cost(approval, regions, workload, *, trusted_sha256, max_regret, mode="single",
               lower=("0","0"), upper=("1","1"), x_error=("0","0"), y_error=("0","0"),
               cancel_event=None):
    q, header, target, errors, costs, groups = request(
        approval, regions, workload, trusted_sha256, max_regret, mode, lower, upper,
        x_error, y_error, cancel_event)
    meter = Meter(q.meter.limits, q.meter.deadline)
    meter.charge(q.meter.work)
    search = replace(q, meter=meter)
    fixed, spans = project(search,target,errors)
    base = plan(search,"auto",errors,fixed,spans)

    def conditional(sub, goal, bounds, j):
        return project(sub,goal,bounds)[1][j]

    stats, lines = costs_for_profiles(search,target,errors,costs,groups,base,spans,conditional)
    p = optimal_share(lines,mode)
    # Check geometric projections against elimination, then prove the
    # optimum using the slopes of the worst profiles at the proposed mix.
    checked, ranges, counts, prices = replay(q,target,errors,costs,groups)
    require((base,spans,stats,lines) == (checked,ranges,counts,prices), "cost_replay_disagreement")
    result = certify(counts,prices,mode,p)
    dispatch(q,target,errors,costs,base,spans,p,None,None,None)
    raw = canonical(dict(**header,result=result))
    require(len(raw) <= q.meter.limits["max_proof_bytes"], "cost_proof_limit")
    q.meter.deadline.check()
    return raw


def main():
    p = parser(__doc__,False)
    args = p.parse_args()
    try:
        raw = solve_cost(**inputs(args))
        with args.out.open("xb") as f:
            f.write(raw)
        print(json.dumps(json.loads(raw)["result"],indent=2))
    except (OptimizationDenied,CapabilityDenied,ValueError,OSError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
