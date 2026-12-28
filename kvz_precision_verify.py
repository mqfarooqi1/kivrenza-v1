"""Check exact error limits for a target worst regret and test a sensor scale."""
import argparse
from fractions import Fraction as F
import json
from pathlib import Path

from kvz_adaptive_verify import error_pair, review_side, section, values
from kvz_capabilities import CapabilityDenied, canonical, sha256, _json, _read
from kvz_integer_verify import OptimizationDenied, require, _exact, MAX_PLAN, MAX_PROOF
from kvz_region_geometry import possible, sub, value
from kvz_regret_verify import prepare, index, inside, exact_text
from kvz_resilience_verify import derived, in_closure, read_point


def problem(approval, regions, trusted_sha256, max_regret, lower, upper, axis, weights, cancel_event):
    require(axis in ("auto", "x", "y"), "invalid_precision_axis")
    target = _exact(max_regret, nonnegative=True)
    rates = error_pair(weights)
    require(sum(rates) > 0, "zero_precision_weights")
    q = prepare(approval, regions, trusted_sha256, lower, upper, "1/1000", cancel_event)
    header = dict(q.header, schema="kivrenza.precision/1", axis=axis, max_regret=exact_text(target),
                  weights=list(map(exact_text, rates)))
    del header["tolerance"]
    return q, header, ("xy" if axis == "auto" else axis), target, rates


def check_obstruction(q, candidate, record, target):
    """A real violation must exist, and its closure must contain the witness."""
    q.meter.charge()
    require(isinstance(record, dict), "invalid_precision_obstruction")
    p = read_point(record["point"])
    require(inside(q, p), "precision_point_outside_box")
    if set(record) == {"point", "requirement"}:
        line, strict = index(candidate.requirements, record["requirement"])
        # Non-strict requirements need an actual negative value somewhere.
        require(value(line, p) <= 0 and (strict or min(value(line,v) for v in q.corners) < 0),
                "false_precision_constraint")
    else:
        require(set(record) == {"point", "cell", "scenario"}, "invalid_precision_event")
        cell = index(q.cells, record["cell"])
        scenario = index(candidate.lines, record["scenario"])
        require(cell.optimum is not None and in_closure(cell.vertices, p), "invalid_precision_cell")
        a, b, c = sub(cell.optimum, scenario)
        excess = (a-target, b, c)
        require(value(excess, p) >= 0 and possible(cell.vertices, q.box+((excess, True),), q.meter),
                "false_precision_loss")
    return p


def meets(item, target):
    return item is not None and -item[0] <= target


def side_limit(q, axis, left, evidence, target):
    require(isinstance(evidence, dict) and set(evidence) == {"limit","blocks"},
            "invalid_precision_side")
    cut = derived(evidence["limit"])
    require(q.corners[0][axis] <= cut <= q.corners[-1][axis], "invalid_precision_cut")
    blocks = evidence["blocks"]
    require(isinstance(blocks, list) and len(blocks) == len(q.candidates), "incomplete_precision_proof")
    # These witnesses rule out extending the side by ANY positive amount.
    for candidate, record in zip(q.candidates, blocks):
        p = check_obstruction(q, candidate, record, target)
        require((p[axis] <= cut if left else p[axis] >= cut), "insufficient_precision_obstruction")
    # Independently check all cells up to the claimed endpoint. Equality
    # can change which candidate is feasible on this side.
    closed, opened, _ = review_side(q, section(axis, cut, left))
    inclusive = meets(closed, target)
    require(inclusive or meets(opened, target), "unsupported_precision_side")
    return cut, inclusive, values(q, closed if inclusive else opened)


def certify(q, axes, target, rates, evidence):
    require(isinstance(evidence, dict), "invalid_precision_evidence")
    if not q.candidates:
        require(not evidence, "unexpected_precision_evidence")
        return dict(status="impossible", reason="empty_frontier")
    fixed = review_side(q, (F(1),0,0))[0]
    if meets(fixed, target):
        require(not evidence, "unnecessary_precision_evidence")
        return dict(status="unbounded", fixed=values(q, fixed), worst_regret=exact_text(-fixed[0]))
    require(set(evidence) == set(axes), "missing_precision_axis")
    alternatives = {}
    viable = []
    for name in axes:
        item = evidence[name]
        require(isinstance(item, dict) and set(item) == {"left","right"}, "invalid_precision_axis_proof")
        i = "xy".index(name)
        l, lc, a = side_limit(q, i, True, item["left"], target)
        r, rc, b = side_limit(q, i, False, item["right"], target)
        option = dict(left_limit=exact_text(l), right_limit=exact_text(r),
                      left_inclusive=lc, right_inclusive=rc)
        if l < r or (l == r and not (lc or rc)):
            option.update(status="impossible")
        else:
            scale = (l-r)/sum(rates)
            attained = lc or rc
            option.update(status="maximum" if attained else "supremum", scale=exact_text(scale),
                          left=a, right=b)
            viable.append((scale, attained, name))
        alternatives[name] = option
    if not viable:
        return dict(status="impossible", reason="exact_observation_insufficient", alternatives=alternatives)
    scale, attained, name = max(viable, key=lambda v: (v[0], v[1]))
    return dict(status=alternatives[name]["status"], axis=name, scale=exact_text(scale),
                error_limits=[exact_text(w*scale) for w in rates], alternatives=alternatives)


def policy(result, rates, requested=None):
    if result["status"] == "impossible":
        return dict(accepted=False, reason=result["reason"])
    if result["status"] == "unbounded":
        return dict(accepted=True, fixed=result["fixed"])
    option = result["alternatives"][result["axis"]]
    limit = F(result["scale"])
    attained = result["status"] == "maximum"
    scale = requested if requested is not None else (limit if attained else limit/2)
    under, over = (scale*w for w in rates)
    lower_cut = F(option["right_limit"])+over
    upper_cut = F(option["left_limit"])-under
    if scale > limit or (scale == limit and not attained):
        return dict(accepted=False, reason="exceeds_limit" if scale > limit else "excluded_endpoint",
                    axis=result["axis"], scale=exact_text(scale),
                    required_at_least=exact_text(lower_cut), required_at_most=exact_text(upper_cut))
    # The left rule permits t <= L-under, the right requires t >= R+over.
    # Strict slack on both sides permits either owner of the measured tie.
    t = (lower_cut+upper_cut)/2
    return dict(accepted=True, axis=result["axis"], scale=exact_text(scale),
                errors=[exact_text(under),exact_text(over)], threshold=exact_text(t),
                equal_to="left" if option["left_inclusive"] or scale < limit else "right",
                left=option["left"], right=option["right"])


def verify_precision(raw, approval, regions, *, trusted_sha256, max_regret, lower=("0","0"),
                     upper=("1","1"), axis="auto", weights=("1","1"), check_scale=None,
                     cancel_event=None):
    q, header, axes, target, rates = problem(approval, regions, trusted_sha256, max_regret,
                                            lower, upper, axis, weights, cancel_event)
    scale = None if check_scale is None else _exact(check_scale, nonnegative=True)
    require(type(raw) is bytes and 0 < len(raw) <= q.meter.limits["max_proof_bytes"],
            "precision_proof_limit")
    try:
        obj = _json(raw)
        require(isinstance(obj, dict) and canonical(obj) == raw and "evidence" in obj
                and all(obj.get(k) == v for k,v in header.items()), "precision_binding_mismatch")
        result = certify(q, axes, target, rates, obj["evidence"])
        require(canonical(dict(**header, evidence=obj["evidence"], result=result)) == raw,
                "invalid_precision_result")
        decision = policy(result, rates, scale)
        q.meter.deadline.check()
        return dict(verified=True, certificate_sha256=sha256(raw), **header, result=result, policy=decision)
    except (CapabilityDenied, ValueError, TypeError, KeyError, IndexError, RecursionError):
        raise OptimizationDenied("invalid_precision_proof") from None


def parser(description, checking):
    p = argparse.ArgumentParser(description=description)
    p.add_argument("approval", type=Path)
    p.add_argument("regions", type=Path)
    if checking:
        p.add_argument("certificate", type=Path)
        p.add_argument("--check-scale", help="test a nonnegative error scale and return a rule if supported")
    else:
        p.add_argument("--out", required=True, type=Path)
    p.add_argument("--trust-sha256", required=True)
    p.add_argument("--max-regret", required=True)
    p.add_argument("--axis", choices=("auto","x","y"), default="auto")
    p.add_argument("--weights", nargs=2, default=("1","1"), metavar=("UNDER","OVER"))
    p.add_argument("--lower", nargs=2, default=("0","0"), metavar=("X","Y"))
    p.add_argument("--upper", nargs=2, default=("1","1"), metavar=("X","Y"))
    return p


def inputs(args):
    return dict(approval=_read(args.approval, MAX_PLAN), regions=_read(args.regions, MAX_PROOF),
                trusted_sha256=args.trust_sha256, lower=args.lower, upper=args.upper, axis=args.axis,
                weights=args.weights, max_regret=args.max_regret)


def main():
    p = parser(__doc__, True)
    args = p.parse_args()
    try:
        report = verify_precision(_read(args.certificate, MAX_PROOF), check_scale=args.check_scale,
                                  **inputs(args))
        print(json.dumps(report, indent=2))
    except (OptimizationDenied, CapabilityDenied, ValueError, OSError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
