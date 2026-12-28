"""Reproduce analytic noisy thresholds and exhaustive conditional comparisons."""
from collections import Counter
from fractions import Fraction as F
from itertools import product
import json

from kvz_adaptive import solve_policy
from kvz_adaptive_verify import verify_policy
from kvz_capabilities import sha256
from regret_audit import cases, exhaustive
from test_integer import reference
from test_regions import materialize, run_map
from test_regret import alternatives


def analytic():
    # For d = speed*x - 2 - width*y, regrets are d and -d clipped
    # to [0,2]. At a common report the two possible extremes differ
    # by width + speed*(under+over). Balance the losses there.
    rows = []
    for axis, width, speed in product("xy", (F(1,7), F(2,3), F(1)), (6, 9)):
        f = alternatives()
        other = "y" if axis == "x" else "x"
        f["slopes"][axis]["scenarios"]["normal"]["baseline"] = str(speed)
        f["slopes"][other]["scenarios"]["stress"]["baseline"] = str(width)
        a, p, _ = run_map(f)
        for under, over in ((F(1,10), F(1,20)), (F(0), F(1,8)), (F(1,9), F(0))):
            args = {"trusted_sha256":sha256(a), axis+"_error":(str(under), str(over))}
            raw = solve_policy(a, p, **args)
            r = verify_policy(raw, a, p, **args)["result"]
            cut = (2+width/2)/speed + (over-under)/2
            bound = (width + speed*(under+over))/2
            rule = r["alternatives"][axis]
            if (r["observe"], rule["threshold"], r["worst_regret"], rule["left"]["a"],
                rule["right"]["b"]) != (axis, str(cut), str(bound), 1, 1):
                raise AssertionError((axis, width, speed, under, over, r))
            rows.append(dict(axis=axis, width=str(width), speed=speed, under=str(under),
                             over=str(over), cut=str(cut), worst_regret=str(bound)))
    return rows


def irregular():
    outcomes = Counter()
    tested = 0
    for i, (spec, lower, upper) in enumerate(cases()):
        a, p, _ = run_map(spec)
        err = (F(1,10), F(1,20))
        args = dict(trusted_sha256=sha256(a), lower=lower, upper=upper,
                    x_error=tuple(map(str,err)), y_error=tuple(map(str,err[::-1])))
        raw = solve_policy(a,p,**args)
        lo, hi = tuple(map(F,lower)), tuple(map(F,upper))
        for k, name in enumerate("xy"):
            under, over = map(F, args[name+"_error"])
            low, high = list(lo), list(hi)
            span = hi[k]-lo[k]
            first, last = lo[k]+span/3, hi[k]-span/4
            interval = name, str(first), str(last)
            checked = verify_policy(raw,a,p,interval=interval,**args)
            d = checked["decision"]
            low[k], high[k] = max(lo[k], first-over), min(hi[k], last+under)
            ref = exhaustive(spec, low, high)
            if ref["status"] == "no_common_decision":
                if d["status"] != "abstain":
                    raise AssertionError((i, interval, d))
            elif (d["status"], d["values"], d["worst_regret"]) != (
                    "conditional", ref["values"], ref["worst_regret"]):
                raise AssertionError((i, interval, d, ref))
            outcomes[d["status"]] += 1
            rule = checked["result"]["alternatives"][name]
            if not rule:
                continue
            # Independently enumerate all feasible actions on a grid.
            # Check reports at both error extremes, the true value and
            # exact equality wherever the threshold is reachable.
            cut = F(rule["threshold"])
            grid = [{x+(y-x)*j/4 for j in range(5)} for x,y in zip(lo,hi)]
            grid[k].update(z for z in (cut-over, cut+under) if lo[k] <= z <= hi[k])
            for point in product(*grid):
                scores = {x: score[0] for x, _, score, ok in reference(materialize(spec,*point)) if ok}
                z = point[k]
                for report in {z-under,z,z+over,cut}:
                    if z-under <= report <= z+over:
                        side = rule["equal_to"] if report == cut else ("left" if report < cut else "right")
                        chosen = tuple(v for _,v in sorted(rule[side].items()))
                        if chosen not in scores or max(scores.values())-scores[chosen] > F(rule["worst_regret"]):
                            raise AssertionError((i, name, point, report))
                        tested += 1
    return dict(interval_checks=dict(outcomes), sampled_reports=tested)


def audit():
    return dict(analytic=analytic(), irregular=irregular())


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2, sort_keys=True))
