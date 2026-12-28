"""Verify a fixed allocation's minimax regret over a closed two-axis box."""
import argparse
from dataclasses import dataclass
from fractions import Fraction as F
from itertools import product
import json
from pathlib import Path

from kvz_capabilities import CapabilityDenied, _json, _read, canonical, sha256
from kvz_integer_verify import OptimizationDenied, _exact, require, MAX_PLAN, MAX_PROOF
from kvz_region_geometry import possible, member, sub, value
from kvz_regions_verify import Guard, Meter, build_candidates, session, verify_regions
from kvz_resilience_verify import derived, encode, in_closure, pair, read_point
from kvz_sensitivity_verify import exact_text


@dataclass(frozen=True)
class Cell:
    vertices: tuple
    optimum: tuple
    decision: dict


@dataclass(frozen=True)
class Problem:
    model: object
    candidates: list
    cells: list
    corners: tuple
    box: tuple
    tolerance: F
    header: dict
    meter: Meter


def prepare(approval, regions, trusted_sha256, lower, upper, tolerance, cancel_event):
    family, limits, deadline = session(approval, trusted_sha256, cancel_event)
    lo, hi, eps = pair(lower), pair(upper), _exact(tolerance)
    require(all(a <= b for a, b in zip(lo, hi)) and eps > 0, "invalid_regret_query")
    corners = tuple(product(*zip(lo, hi)))
    box = tuple((line, False) for line in (
        (-lo[0], 1, 0), (hi[0], -1, 0), (-lo[1], 0, 1), (hi[1], 0, -1)))
    verified = verify_regions(regions, approval, trusted_sha256=trusted_sha256,
                              cancel_event=Guard(deadline), _cells=True)
    meter = Meter(limits, deadline)
    meter.charge(verified["summary"]["verification_work_records"])
    frontier = json.loads(regions)["junction"]["root_stages"][-1]["frontier"]
    model, candidates = build_candidates(family, frontier, meter)
    cells = []
    for record in verified["cells"]:
        meter.charge()
        vertices = tuple(map(read_point, record["vertices"]))
        winner = record["winner"]
        if winner is None:
            cells.append(Cell(vertices, None, None))
        else:
            line = winner["maximin_affine"]
            cells.append(Cell(vertices, tuple(F(line[k]) for k in ("intercept", "x", "y")),
                              winner["values"]))
    header = dict(schema="kivrenza.minimax-regret/1", family_sha256=trusted_sha256,
                  regions_sha256=sha256(regions), lower=encode(lo), upper=encode(hi),
                  tolerance=exact_text(eps))
    return Problem(model, candidates, cells, corners, box, eps, header, meter)


def index(seq, i):
    require(type(i) is int and 0 <= i < len(seq), "invalid_regret_index")
    return seq[i]


def inside(problem, point):
    return all(value(line, point) >= 0 for line, _ in problem.box)


def check_alternatives(q, evidence, chosen, radius):
    require(isinstance(evidence, list) and len(evidence) == len(q.candidates),
            "incomplete_regret_coverage")
    for candidate, item in zip(q.candidates, evidence):
        q.meter.charge()
        require(isinstance(item, dict), "invalid_regret_evidence")
        if set(item) == {"corner", "requirement"}:
            point = index(q.corners, item["corner"])
            line, strict = index(candidate.requirements, item["requirement"])
            v = value(line, point)
            require(v < 0 or (strict and v == 0), "false_regret_exclusion")
            continue
        require(chosen is not None and set(item) == {"cell", "limit", "scenario"},
                "missing_regret_exclusion")
        cell = index(q.cells, item["cell"])
        line = index(candidate.lines, item["scenario"])
        point = read_point(item["limit"])
        # A boundary is usable only if real points of this cell approach
        # it from within the requested box. Convexity then gives a segment.
        require(cell.optimum is not None and inside(q, point)
                and in_closure(cell.vertices, point)
                and possible(cell.vertices, q.box, q.meter), "unreachable_regret_limit")
        bound = value(sub(cell.optimum, line), point)
        require(bound > radius or (bound == radius and candidate.rank <= chosen.rank),
                "insufficient_regret_bound")


def check_winner(q, r):
    require(isinstance(r, dict) and set(r) == {
        "status", "candidate", "values", "worst_regret", "cell", "limit", "witness",
        "witness_regret", "witness_optimum"} and r["status"] in ("maximum", "supremum"),
        "invalid_regret_result")
    chosen = index(q.candidates, r["candidate"])
    require(canonical(r["values"]) == canonical(dict(zip(q.model.names, chosen.x))),
            "wrong_regret_decision")
    for line, strict in chosen.requirements:
        q.meter.charge(4)
        minimum = min(value(line, p) for p in q.corners)
        require(minimum > 0 or (not strict and minimum == 0), "nonuniform_decision")
    radius = derived(r["worst_regret"])
    cell = index(q.cells, r["cell"])
    limit, witness = read_point(r["limit"]), read_point(r["witness"])
    require(cell.optimum is not None and in_closure(cell.vertices, limit) and inside(q, limit)
            and member(cell.vertices, witness) and inside(q, witness)
            and canonical(cell.decision) == canonical(r["witness_optimum"]),
            "invalid_regret_witness")

    def gap(p):
        q.meter.charge(len(chosen.lines))
        return value(cell.optimum, p) - min(value(line, p) for line in chosen.lines)

    actual = gap(witness)
    require(gap(limit) == radius and actual == derived(r["witness_regret"]),
            "incorrect_regret_value")
    attained = r["status"] == "maximum"
    if attained:
        require(limit == witness, "unattained_regret_maximum")
    else:
        require(0 < radius - actual <= q.tolerance, "invalid_regret_approximation")
    # Independently ask whether ANY real point beats the claimed upper
    # bound. For an open supremum even equality would falsify the claim.
    for other in q.cells:
        if other.optimum is None:
            require(not possible(other.vertices, q.box, q.meter), "infeasible_regret_cell")
            continue
        for line in chosen.lines:
            a, b, c = sub(other.optimum, line)
            forbidden = q.box + (((a-radius, b, c), attained),)
            require(not possible(other.vertices, forbidden, q.meter), "regret_counterexample")
    return chosen, radius


def verify_regret(raw, approval, regions, *, trusted_sha256, lower=("0", "0"),
                  upper=("1", "1"), tolerance="1/1000", cancel_event=None):
    q = prepare(approval, regions, trusted_sha256, lower, upper, tolerance, cancel_event)
    require(type(raw) is bytes and 0 < len(raw) <= q.meter.limits["max_proof_bytes"],
            "regret_proof_limit")
    try:
        cert = _json(raw)
        require(isinstance(cert, dict) and canonical(cert) == raw
                and set(cert) == set(q.header) | {"result", "evidence"}
                and all(cert[k] == v for k, v in q.header.items()), "regret_binding_mismatch")
        r = cert["result"]
        if r == {"status": "no_common_decision"}:
            chosen, radius = None, None
        else:
            chosen, radius = check_winner(q, r)
        check_alternatives(q, cert["evidence"], chosen, radius)
        q.meter.deadline.check()
        return dict(verified=True, certificate_sha256=sha256(raw), **cert)
    except (CapabilityDenied, ValueError, TypeError, KeyError, IndexError, RecursionError):
        raise OptimizationDenied("invalid_regret_proof") from None


def parser(description, checking):
    p = argparse.ArgumentParser(description=description)
    p.add_argument("approval", type=Path)
    p.add_argument("regions", type=Path)
    if checking:
        p.add_argument("certificate", type=Path)
    else:
        p.add_argument("--out", required=True, type=Path)
    p.add_argument("--trust-sha256", required=True)
    p.add_argument("--lower", nargs=2, default=("0", "0"), metavar=("X", "Y"))
    p.add_argument("--upper", nargs=2, default=("1", "1"), metavar=("X", "Y"))
    p.add_argument("--tolerance", default="1/1000")
    return p


def inputs(args):
    return dict(approval=_read(args.approval, MAX_PLAN), regions=_read(args.regions, MAX_PROOF),
                trusted_sha256=args.trust_sha256, lower=args.lower, upper=args.upper,
                tolerance=args.tolerance)


def main():
    p = parser(__doc__, True)
    args = p.parse_args()
    try:
        report = verify_regret(_read(args.certificate, MAX_PROOF), **inputs(args))
        print(json.dumps(report, indent=2))
    except (OptimizationDenied, CapabilityDenied, ValueError, OSError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
