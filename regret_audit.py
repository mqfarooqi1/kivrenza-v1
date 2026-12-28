"""Differential audit using exhaustive assignments and line intersections."""
from collections import Counter
from copy import deepcopy
from fractions import Fraction as F
from itertools import combinations, product
import json
from pathlib import Path
import random

from kvz_capabilities import sha256
from kvz_regret import solve_regret
from kvz_regret_verify import verify_regret
from test_integer import reference
from test_regions import run_map
from test_regret import alternatives, split_feasibility, strict_edge


def at(line, p):
    a, b, c = line
    return a + b*p[0] + c*p[1]


def minus(a, b):
    return tuple(i-j for i, j in zip(a, b))


def vertices(rows):
    # Each bounded closed polygon, segment or point has vertices where
    # two nonparallel constraints bind, even on a degenerate query box.
    points = set()
    for (a,b,c), (d,e,f) in combinations(rows, 2):
        det = b*f - c*e
        if det:
            p = (c*d - a*f)/det, (a*e - b*d)/det
            if all(at(line, p) >= 0 for line in rows):
                points.add(p)
    return points


def reachable(points, strict):
    # A convex average works if each strict inequality has some slack.
    return points and all(any(at(row, p) > 0 for p in points) for row in strict)


def exhaustive(spec, lo, hi):
    m = deepcopy(spec["model"])
    axes = [spec["slopes"][k] for k in ("x","y")]
    scenarios = sorted(m["scenarios"], key=lambda s: s["id"])
    corners = list(product(*zip(lo, hi)))
    box = [(-lo[0],1,0),(hi[0],-1,0),(-lo[1],0,1),(hi[1],0,-1)]
    budget = F(m["budget"]), F(axes[0]["budget"]), F(axes[1]["budget"])
    m["budget"] = str(max(at(budget, p) for p in corners))
    fixed, pieces = [], []
    for vector, margins, score, _ in reference(m):
        lines, strict = [], []
        rows = box + [(budget[0]+score[2], *budget[1:])]
        for s, margin in zip(scenarios, margins):
            slopes = [axis["scenarios"][s["id"]] for axis in axes]
            line = (margin, *(F(d["baseline"]) for d in slopes))
            floor = (F(s["floor"]), *(F(d["floor"]) for d in slopes))
            lines.append(line)
            rows.append(minus(line, floor))
            if s["require_positive"]:
                strict.append(line)
                rows.append(line)
        if all(at(r,p) >= 0 for r in rows for p in corners) and all(
                at(r,p) > 0 for r in strict for p in corners):
            fixed.append((vector, score[1:], lines))
        # Compare against every feasible allocation directly. Split only
        # where that allocation changes its own worst scenario.
        for active in lines:
            points = vertices(rows + [minus(other, active) for other in lines if other != active])
            if reachable(points, strict):
                pieces.append((active, points, strict))
    if not fixed:
        return dict(status="no_common_decision")
    results = []
    for vector, rank, lines in fixed:
        worst = (F(-1), False)
        for active, points, strict in pieces:
            for line in lines:
                gaps = {p: at(active,p)-at(line,p) for p in points}
                radius = max(gaps.values())
                face = [p for p in points if gaps[p] == radius]
                worst = max(worst, (radius, reachable(face, strict)))
        results.append((-worst[0], rank, vector, worst[1]))
    negative, _, vector, attained = max(results)
    names = sorted(v["id"] for v in m["variables"])
    return dict(status="maximum" if attained else "supremum",
                worst_regret=str(-negative), values=dict(zip(names, vector)))


def cases():
    demo = json.loads(Path(__file__).with_name("regret.example.json").read_bytes())
    for f in (demo, split_feasibility(), strict_edge()):
        yield f, ("0","0"), ("1","1")
    rng = random.Random(81)
    for i in range(24):
        f = alternatives()
        m = f["model"]
        m["budget"] = "2"
        m["variables"].append(dict(m["variables"][0], id="c"))
        m["constraints"][0]["coefficients"]["c"] = "1"
        for v in m["variables"]:
            v.update(cost=str(rng.randint(1,4)),
                     effects={s: str(rng.randint(-2,6)) for s in ("normal","stress")})
        for s in m["scenarios"]:
            s.update(floor=str(rng.randint(-4,0)), require_positive=i%4 == 0)
        for axis in f["slopes"].values():
            axis["budget"] = str(rng.randint(-1,3))
            for slope in axis["scenarios"].values():
                slope.update(baseline=str(rng.randint(-3,3)), floor=str(rng.randint(-2,2)))
        yield f, ("1/5","1/7"), ("1/5" if i%5 == 0 else "9/10", "6/7")


def audit():
    records = []
    for i, (spec, lower, upper) in enumerate(cases()):
        expected = exhaustive(spec, tuple(map(F, lower)), tuple(map(F, upper)))
        approval, regions, _ = run_map(spec)
        args = dict(trusted_sha256=sha256(approval), lower=lower, upper=upper)
        raw = solve_regret(approval, regions, **args)
        actual = verify_regret(raw, approval, regions, **args)["result"]
        if any(actual.get(k) != v for k,v in expected.items()):
            raise AssertionError((i, expected, actual))
        records.append(dict(case=i, lower=lower, upper=upper, **expected))
    return dict(matched=len(records), statuses=dict(Counter(r["status"] for r in records)),
                cases=records)


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2, sort_keys=True))
