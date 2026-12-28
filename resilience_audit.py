"""Compare certified distance limits and witnesses with fresh point solves."""
import argparse
from copy import deepcopy
from fractions import Fraction as F
import json
from pathlib import Path

from kvz_capabilities import sha256
from kvz_integer_verify import seal_integer
from kvz_junction import solve_junction
from kvz_junction_verify import verify_junction
from kvz_regions import solve_regions
from kvz_regions_verify import seal_regions
from kvz_resilience import solve_resilience
from kvz_resilience_verify import verify_resilience


def instantiate(spec, xy):
    model = deepcopy(spec["model"])
    for axis, q in zip(("x", "y"), map(F, xy)):
        slope = spec["slopes"][axis]
        model["budget"] = str(F(model["budget"]) + q*F(slope["budget"]))
        for s in model["scenarios"]:
            for field in ("baseline", "floor"):
                s[field] = str(F(s[field]) + q*F(slope["scenarios"][s["id"]][field]))
    return model


def audit():
    spec = json.loads(Path(__file__).with_name("regions.example.json").read_bytes())
    plan = seal_regions(spec)
    trust = sha256(plan)
    regions = solve_regions(plan, trusted_sha256=trust)
    checks = {}
    cases = []
    for origin, metric in [(("1/8", "1/4"), "l1"), (("1/8", "1/4"), "linf"),
                           (("1/3", "1/3"), "l1"), (("3/7", "5/8"), "linf")]:
        args = dict(trusted_sha256=trust, origin=origin, metric=metric)
        proof = solve_resilience(plan, regions, **args)
        report = verify_resilience(proof, plan, regions, **args)
        r = report["result"]
        for xy, expected in ((origin, report["origin_decision"]), (r["limit"], r["limit_decision"]),
                             (r["witness"], r["witness_decision"])):
            key = tuple(xy)
            if key not in checks:
                a = seal_integer(instantiate(spec, xy))
                cold = solve_junction(a, trusted_sha256=sha256(a))
                checks[key] = verify_junction(cold, a, trusted_sha256=sha256(a))["winner"]
            if checks[key]["values"] != expected:
                raise ValueError("point solve disagrees with certified map")
        cases.append(dict(origin=origin, metric=metric, status=r["status"], radius=r["radius"],
                          limit=r["limit"], witness=r["witness"], witness_distance=r["witness_distance"],
                          initial_maximin=checks[origin]["maximin"],
                          changed_maximin=checks[tuple(r["witness"])]["maximin"],
                          certificate_bytes=len(proof)))
    return dict(synthetic=True, family_sha256=trust, regions_sha256=sha256(regions),
                weights=["1","1"], target="any", tolerance="1/1000",
                verified_cases=cases, distinct_fresh_solves=len(checks))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = json.dumps(audit(), indent=2) + "\n"
    with args.output.open("x", encoding="utf8", newline="\n") as f:
        f.write(output)
    print(output)
