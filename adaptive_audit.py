"""Analytic two-choice families and independent checks on irregular examples."""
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


def evaluate(spec, lower=("0","0"), upper=("1","1")):
    a, p, _ = run_map(spec)
    args = dict(trusted_sha256=sha256(a), lower=lower, upper=upper)
    raw = solve_policy(a, p, **args)
    return verify_policy(raw, a, p, **args)["result"]


def analytic():
    # d = slope * observed - 2 - width * hidden.
    # A has regret clamp(d,0,2), B has regret clamp(-d,0,2).
    # At the balance cut, the two hidden extremes force loss width/2
    # for any choice. The switch there meets this bound everywhere.
    records = []
    for axis, width, speed in product("xy", (F(1,7), F(2,3), F(1), F(3,2)), (6,7,9)):
        f = alternatives()
        hidden = "y" if axis == "x" else "x"
        f["slopes"][axis]["scenarios"]["normal"]["baseline"] = str(speed)
        f["slopes"][hidden]["scenarios"]["stress"]["baseline"] = str(width)
        r = evaluate(f)
        rule = r["alternatives"][axis]
        expected = (axis, str((2+width/2)/speed), str(width/2), "2", "2", 1, 1)
        actual = (r["observe"], rule["threshold"], r["worst_regret"], r["fixed"]["worst_regret"],
                  r["alternatives"][hidden]["worst_regret"], rule["left"]["a"], rule["right"]["b"])
        if actual != expected:
            raise AssertionError((actual, expected))
        records.append(dict(axis=axis, width=str(width), speed=speed,
                            threshold=rule["threshold"], regret=r["worst_regret"]))
    return records


def irregular():
    points = 0
    counts = {}
    for i, (spec, lower, upper) in enumerate(cases()):
        r = evaluate(spec, lower, upper)
        lo, hi = tuple(map(F, lower)), tuple(map(F, upper))
        ref = exhaustive(spec, lo, hi)
        fixed = r["fixed"]
        if (None if fixed is None else fixed["worst_regret"]) != ref.get("worst_regret"):
            raise AssertionError(("baseline", i))
        counts[r["status"]] = counts.get(r["status"], 0) + 1
        # Check each returned rule against all integer assignments at a
        # small grid augmented by the proposed cut. This is a witness
        # cross-check, not a continuous optimality test.
        for axis, name in enumerate("xy"):
            rule = r["alternatives"][name]
            if rule is None:
                continue
            cut = F(rule["threshold"])
            grid = [{a+(b-a)*j/4 for j in range(5)} for a,b in zip(lo,hi)]
            grid[axis].add(cut)
            for point in product(*grid):
                side = rule["equal_to"] if point[axis] == cut else ("left" if point[axis] < cut else "right")
                allocation = tuple(v for _,v in sorted(rule[side].items()))
                scores = {x: rank[0] for x, _, rank, ok in reference(materialize(spec,*point)) if ok}
                if allocation not in scores or max(scores.values())-scores[allocation] > F(rule["worst_regret"]):
                    raise AssertionError((i, name, point))
                points += 1
    return dict(fixed_comparisons=sum(counts.values()), statuses=counts, rule_points=points)


def audit():
    return dict(analytic=analytic(), irregular=irregular())


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2, sort_keys=True))
