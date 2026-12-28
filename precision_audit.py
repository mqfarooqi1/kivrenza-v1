"""Closed-form precision limits and cross-checks against the forward solver."""
from collections import Counter
from fractions import Fraction as F
from itertools import product
import json

from kvz_adaptive import solve_policy
from kvz_capabilities import sha256
from kvz_precision import solve_precision
from kvz_precision_verify import verify_precision
from regret_audit import cases
from test_regions import run_map
from test_regret import alternatives


def analytic():
    rows = []
    for axis, width, speed in product("xy", (F(1,7), F(2,3), F(1)), (6,9)):
        f = alternatives()
        hidden = "y" if axis == "x" else "x"
        f["slopes"][axis]["scenarios"]["normal"]["baseline"] = str(speed)
        f["slopes"][hidden]["scenarios"]["stress"]["baseline"] = str(width)
        a, p, _ = run_map(f)
        for u, v in ((1,1), (2,1), (0,3)):
            args = dict(trusted_sha256=sha256(a), max_regret="1", weights=(str(u),str(v)))
            raw = solve_precision(a,p,**args)
            report = verify_precision(raw,a,p,**args)
            r, rule = report["result"], report["policy"]
            # Worst losses are speed*(t+u*s)-2 and 2+width-speed*(t-v*s).
            # Setting both to 1 determines s and t without map geometry.
            scale = (2-width)/(speed*(u+v))
            cut = F(3,speed)-u*scale
            got = r["status"], r["axis"], r["scale"], rule["threshold"]
            if got != ("maximum", axis, str(scale), str(cut)):
                raise AssertionError((axis, width, speed, u, v, got))
            rows.append(dict(axis=axis, width=str(width), speed=speed, weights=[u,v],
                             scale=str(scale), cut=str(cut)))
    return rows


def forward_checks():
    results = Counter()
    probes = 0
    for i, (spec, lower, upper) in enumerate(cases()):
        a, p, _ = run_map(spec)
        common = dict(trusted_sha256=sha256(a), lower=lower, upper=upper)
        zero = json.loads(solve_policy(a,p,**common))["result"]
        # Choose a target between the exact and fixed scores when possible.
        first = F(zero.get("worst_regret","0"))
        last = F(zero["fixed"]["worst_regret"]) if zero["fixed"] else first+2
        target = (first+last)/2
        args = dict(max_regret=str(target), **common)
        raw = solve_precision(a,p,**args)
        r = verify_precision(raw,a,p,**args)["result"]
        results[r["status"]] += 1
        limit = F(r.get("scale","1"))
        for s in sorted({F(0), limit/2, limit, limit+F(1,10000)}):
            errors = (str(s),str(s))
            forward = json.loads(solve_policy(a,p,x_error=errors,y_error=errors,**common))["result"]
            feasible = forward["status"] != "no_policy" and F(forward["worst_regret"]) <= target
            checked = verify_precision(raw,a,p,check_scale=str(s),**args)
            if checked["policy"]["accepted"] != feasible:
                raise AssertionError((i, s, target, r, forward))
            probes += 1
    return dict(cases=sum(results.values()), outcomes=dict(results), scales=probes)


def audit():
    return dict(analytic=analytic(), forward=forward_checks())


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2, sort_keys=True))
