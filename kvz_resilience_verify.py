"""Check the shortest change to a decision on a certified two-axis map."""
import argparse
from dataclasses import dataclass
from fractions import Fraction as F
from itertools import product
import json
from pathlib import Path
import re

from kvz_capabilities import CapabilityDenied, _json, _read, canonical, sha256
from kvz_integer_verify import _exact, OptimizationDenied, require, MAX_PLAN, MAX_PROOF
from kvz_region_geometry import cross, member, possible
from kvz_regions_verify import session, verify_regions, Guard, Meter
from kvz_sensitivity_verify import exact_text, MAX_ENDPOINT_CHARS


SCHEMA = "kivrenza.decision-resilience/1"


def pair(raw, *, positive=False):
    require(isinstance(raw, (list, tuple)) and len(raw) == 2, "invalid_resilience_pair")
    p = tuple(_exact(v) for v in raw)
    require(all(v > 0 if positive else 0 <= v <= 1 for v in p), "invalid_resilience_range")
    return p


def encode(point):
    return [exact_text(q) for q in point]


def derived(s):
    # Derived distances can be much longer than approved input numbers.
    require(isinstance(s, str) and 0 < len(s) <= MAX_ENDPOINT_CHARS
            and re.fullmatch(r"[0-9]+(?:/[1-9][0-9]*)?", s), "invalid_resilience_number")
    q = F(s)
    require(str(q) == s, "noncanonical_resilience_number")
    return q


def read_point(raw):
    require(isinstance(raw, list) and len(raw) == 2, "invalid_resilience_point")
    return tuple(derived(q) for q in raw)


@dataclass(frozen=True)
class Request:
    origin: tuple
    weights: tuple
    metric: str
    target: str
    tolerance: F

    def record(self):
        return dict(origin=encode(self.origin), weights=encode(self.weights),
                    metric=self.metric, target=self.target, tolerance=exact_text(self.tolerance))

    def distance(self, point):
        moves = [w * abs(a-b) for a, b, w in zip(point, self.origin, self.weights)]
        return sum(moves) if self.metric == "l1" else max(moves)


def in_closure(cell, p):
    if len(cell) <= 2:
        return p in cell or member(cell, p)
    return all(cross(a, b, p) >= 0 for a, b in zip(cell, cell[1:]+cell[:1]))


def outcome(cells, p, meter):
    matches = []
    for cell, decision in cells:
        meter.charge()
        if member(cell, p):
            matches.append(decision)
    require(len(matches) == 1, "resilience_partition_mismatch")
    return matches[0]


def eligible(base, other, target):
    if target == "switch":
        return base is not None and other is not None and base != other
    if target == "feasibility":
        return (base is None) != (other is None)
    return base != other


def prepare(approval, regions, trusted_sha256, origin, weights, metric, target, tolerance, cancel_event):
    _, limits, deadline = session(approval, trusted_sha256, cancel_event)
    require(metric in ("l1", "linf") and target in ("any", "switch", "feasibility"),
            "invalid_resilience_request")
    query = Request(pair(origin), pair(weights, positive=True), metric, target, _exact(tolerance))
    require(query.tolerance > 0, "invalid_resilience_tolerance")
    verified = verify_regions(regions, approval, trusted_sha256=trusted_sha256,
                              cancel_event=Guard(deadline), _cells=True)
    meter = Meter(limits, deadline)
    meter.charge(verified["summary"]["verification_work_records"])
    cells = []
    for record in verified["cells"]:
        meter.charge()
        cell = tuple(read_point(v) for v in record["vertices"])
        label = record["winner"]
        cells.append((cell, None if label is None else label["values"]))
    base = outcome(cells, query.origin, meter)
    require(target != "switch" or base is not None, "switch_requires_feasible_origin")
    targets = [i for i, (_, d) in enumerate(cells) if eligible(base, d, target)]
    header = dict(schema=SCHEMA, family_sha256=trusted_sha256,
                  regions_sha256=verified["certificate_sha256"], request=query.record(),
                  origin_decision=base, checked_cells=len(cells), target_cells=len(targets))
    return query, cells, targets, header, meter


def ball(query, radius, strict):
    """Four halfspaces for a diamond or rectangle around the origin."""
    x, y = query.origin
    wx, wy = query.weights
    if query.metric == "l1":
        normals = product((-wx, wx), (-wy, wy))
    else:
        normals = ((wx, 0), (-wx, 0), (0, wy), (0, -wy))
    return [((radius + a*x + b*y, -a, -b), strict) for a, b in normals]


def verify_resilience(raw, approval, regions, *, trusted_sha256, origin,
                      weights=("1", "1"), metric="l1", target="any",
                      tolerance="1/1000", cancel_event=None):
    query, cells, targets, header, meter = prepare(
        approval, regions, trusted_sha256, origin, weights, metric, target, tolerance, cancel_event)
    require(type(raw) is bytes and 0 < len(raw) <= meter.limits["max_proof_bytes"],
            "resilience_proof_limit")
    try:
        cert = _json(raw)
        require(isinstance(cert, dict) and canonical(cert) == raw and set(cert) == set(header) | {"result"}
                and canonical({k: cert[k] for k in header}) == canonical(header),
                "resilience_binding_mismatch")
        r = cert["result"]
        if not targets:
            require(r == {"status": "unreachable"}, "false_resilience_event")
        else:
            require(isinstance(r, dict) and set(r) == {"status", "radius", "target_cell", "limit",
                    "limit_decision", "witness", "witness_distance", "witness_decision"}
                    and r["status"] in ("minimum", "infimum"), "invalid_resilience_result")
            radius = derived(r["radius"])
            i = r["target_cell"]
            require(type(i) is int and i in targets, "invalid_resilience_cell")
            cell, decision = cells[i]
            limit, witness = read_point(r["limit"]), read_point(r["witness"])
            require(in_closure(cell, limit) and query.distance(limit) == radius,
                    "invalid_resilience_limit")
            require(canonical(outcome(cells, limit, meter)) == canonical(r["limit_decision"]),
                    "invalid_limit_decision")
            cost = query.distance(witness)
            require(member(cell, witness) and cost == derived(r["witness_distance"])
                    and canonical(decision) == canonical(r["witness_decision"]),
                    "invalid_resilience_witness")
            minimum = r["status"] == "minimum"
            if minimum:
                require(limit == witness and cost == radius, "unattained_minimum")
            else:
                require(radius < cost <= radius + query.tolerance, "invalid_open_witness")
            # Prove a global lower bound independently of the projection search.
            # For an open threshold, even equality must be impossible everywhere.
            forbidden = ball(query, radius, strict=minimum)
            for j in targets:
                require(not possible(cells[j][0], forbidden, meter), "resilience_counterexample")
        meter.deadline.check()
        return dict(verified=True, certificate_sha256=sha256(raw), **cert)
    except (CapabilityDenied, ValueError, TypeError, KeyError, IndexError, RecursionError):
        raise OptimizationDenied("invalid_resilience_proof") from None


def parser(description, checking):
    p = argparse.ArgumentParser(description=description)
    p.add_argument("approval", type=Path)
    p.add_argument("regions", type=Path)
    if checking:
        p.add_argument("certificate", type=Path)
    else:
        p.add_argument("--out", required=True, type=Path)
    p.add_argument("--trust-sha256", required=True)
    p.add_argument("--at", required=True, nargs=2, metavar=("X", "Y"))
    p.add_argument("--weights", nargs=2, default=("1", "1"), metavar=("WX", "WY"))
    p.add_argument("--metric", choices=("l1", "linf"), default="l1")
    p.add_argument("--target", choices=("any", "switch", "feasibility"), default="any")
    p.add_argument("--tolerance", default="1/1000")
    return p


def inputs(args):
    return dict(approval=_read(args.approval, MAX_PLAN), regions=_read(args.regions, MAX_PROOF),
                trusted_sha256=args.trust_sha256, origin=args.at, weights=args.weights,
                metric=args.metric, target=args.target, tolerance=args.tolerance)


def main():
    p = parser(__doc__, True)
    args = p.parse_args()
    try:
        verified = verify_resilience(_read(args.certificate, MAX_PROOF), **inputs(args))
        print(json.dumps(verified, indent=2))
    except (OptimizationDenied, CapabilityDenied, ValueError, OSError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
