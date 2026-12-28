"""Check stopping ranges against exhaustive allocation and line-intersection scores."""
from collections import Counter
from fractions import Fraction as F
import json

from kvz_capabilities import sha256
from kvz_sequential import solve_sequential
from kvz_sequential_verify import verify_sequential
from regret_audit import cases, exhaustive
from test_regions import run_map


def covers(spans, x):
    for s in spans:
        lo, hi = F(s["lower"]), F(s["upper"])
        if (lo < x or lo == x and s["lower_closed"]) and (x < hi or x == hi and s["upper_closed"]):
            return True
    return False


def probes(sweep):
    knots = sorted({F(s[k]) for key in ("stop","unresolved") for s in sweep[key]
                    for k in ("lower","upper")})
    return sorted(set(knots + [(a+b)/2 for a,b in zip(knots, knots[1:])]))


def audit():
    counts = Counter()
    rows = []
    for i, (spec, lower, upper) in enumerate(cases()):
        a,p,_ = run_map(spec)
        target = F(i%4, 2)
        errors = [("1/10","1/20"),("0","1/7")] if i%2 else [("0","0")]*2
        args = dict(trusted_sha256=sha256(a), lower=lower, upper=upper,
                    x_error=errors[0], y_error=errors[1], max_regret=str(target))
        raw = solve_sequential(a,p,**args)
        report = verify_sequential(raw,a,p,**args)
        result = report["result"]
        lo, hi = tuple(map(F,lower)), tuple(map(F,upper))

        def reference(bounds):
            r = exhaustive(spec,*bounds)
            return "worst_regret" in r and F(r["worst_regret"]) <= target

        if reference((lo, hi)) != result["fixed"]:
            raise AssertionError(("fixed", i))
        for j, name in enumerate("xy"):
            sweep = result["axes"][name]
            u, v = map(F,errors[j])
            for reading in probes(sweep):
                low, high = list(lo), list(hi)
                low[j], high[j] = max(lo[j], reading-v), min(hi[j], reading+u)
                stop = reference((low, high))
                if covers(sweep["stop"],reading) != stop or covers(sweep["unresolved"],reading) == stop:
                    raise AssertionError(("first", i, name, reading))
                counts["first_stop" if stop else "first_unresolved"] += 1
                if stop or result["first"] != name:
                    continue
                step = verify_sequential(raw,a,p,**args,**{name:str(reading)})["step"]
                k = 1-j
                if step["action"] == "observe":
                    second = step["remaining"]
                    readings = probes(second)
                else:
                    if step["action"] != "abstain":
                        raise AssertionError(("unexpected decision", i, name, reading))
                    second = dict(stop=[])
                    readings = [(lo[k]+hi[k])/2]
                for z in readings:
                    u2,v2 = map(F,errors[k])
                    low[k], high[k] = max(lo[k], z-v2), min(hi[k], z+u2)
                    ok = reference((low, high))
                    if covers(second["stop"], z) != ok:
                        raise AssertionError(("second", i, reading, z))
                    counts["second_stop" if ok else "second_unresolved"] += 1
        rows.append(dict(case=i, target=str(target), first=result["first"],
                         coverage={k:v["coverage"] for k,v in result["axes"].items()}))
    return dict(checks=dict(counts), cases=rows)


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2, sort_keys=True))
