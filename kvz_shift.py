"""Detect workload changes and distinguish cost pressure from savings evidence."""
from fractions import Fraction as F
import json

from kvz_capabilities import CapabilityDenied, canonical
from kvz_integer_verify import OptimizationDenied, require
from kvz_shift_verify import (SCALE, check_previous, inputs, parser, prepare, reference, report)


def scan(q, runs, features, tests, threshold):
    """Advance all active channels together using scaled integer balances."""
    balances = dict.fromkeys(tests,0)
    alarms = {}
    t = 0
    for pair,count in runs:
        factors = {}
        for name in balances:
            key,direction,limit,width = tests[name]
            factor = (width + direction*(features[pair][key]-limit))/width
            require(factor >= 0,"negative_evidence_factor")
            factors[name] = factor.numerator,factor.denominator
        for _ in range(count):
            if not balances:
                return alarms
            t += 1
            if t % 128 == 1:
                q.meter.deadline.check()
            weight_den = t*(t+1)
            for name,amount in list(balances.items()):
                u,v = factors[name]
                current = (amount*weight_den + SCALE)*u//(v*weight_den)
                # Compare without rounding the unused mass of future starts.
                numerator = current*(t+1)+SCALE
                denominator = SCALE*(t+1)
                if numerator*threshold.denominator >= denominator*threshold.numerator:
                    alarms[name] = t,F(numerator,denominator)
                    del balances[name]
                else:
                    balances[name] = current
    return alarms


def solve_shift(approval, regions, workload, cost_proof, log, *, previous=None, **options):
    args = prepare(approval,regions,workload,cost_proof,log,**options)
    q, header, runs, features, tests, threshold = args
    check_previous(*args,previous)
    alarms = scan(q,runs,features,tests,threshold)
    require(alarms == reference(q,runs,features,tests,threshold), "shift_replay_disagreement")
    raw = canonical(report(header,runs,features,tests,threshold,alarms))
    require(len(raw) <= q.meter.limits["max_proof_bytes"], "shift_proof_limit")
    q.meter.deadline.check()
    return raw


def main():
    p = parser(__doc__,False)
    args = p.parse_args()
    try:
        raw = solve_shift(**inputs(args))
        with args.out.open("xb") as f:
            f.write(raw)
        print(json.dumps(json.loads(raw),indent=2))
    except (OptimizationDenied,CapabilityDenied,ValueError,OSError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
