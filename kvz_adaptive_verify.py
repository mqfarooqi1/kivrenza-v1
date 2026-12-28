"""Verify the optimal value of observing one input and branching once."""
import argparse
from dataclasses import replace
from fractions import Fraction as F
from itertools import product
import json
from pathlib import Path

from kvz_capabilities import CapabilityDenied, _json, _read, canonical, sha256
from kvz_integer_verify import OptimizationDenied, require, MAX_PLAN, MAX_PROOF, _exact
from kvz_region_geometry import center, clip, hull, member, sub, value
from kvz_regret_verify import prepare, derived, exact_text


def error_pair(raw):
    require(isinstance(raw, (tuple, list)) and len(raw) == 2, "invalid_measurement_error")
    return tuple(_exact(v, nonnegative=True) for v in raw)


def problem(approval, regions, trusted_sha256, lower, upper, axis, cancel_event, x_error, y_error):
    require(axis in ("auto", "x", "y"), "invalid_observation_axis")
    errors = dict(x=error_pair(x_error), y=error_pair(y_error))
    q = prepare(approval, regions, trusted_sha256, lower, upper, "1/1000", cancel_event)
    header = dict(q.header, schema="kivrenza.adaptive-policy/1", axis=axis)
    del header["tolerance"]
    if any(any(pair) for pair in errors.values()):
        header.update(schema="kivrenza.adaptive-policy/2",
                      errors={k: list(map(exact_text, v)) for k, v in errors.items()})
    return q, header, ("xy" if axis == "auto" else axis), errors


def reading_bounds(q, i, error):
    under, over = error
    return q.corners[0][i]-under, q.corners[-1][i]+over


def signed_cut(raw):
    if isinstance(raw, str) and raw.startswith("-"):
        v = -derived(raw[1:])
        require(v < 0, "noncanonical_policy_cut")
        return v
    return derived(raw)


def section(axis, t, left):
    sign = 1 if left else -1
    return (sign*t, -sign if axis == 0 else 0, -sign if axis == 1 else 0)


def review_side(q, line):
    """Best values on the closed side, open side and any infinitesimal extension.

    The third value is a lower bound for EVERY larger side. A cell
    touching the cut only in its closure still contributes to that bound.
    """
    box = clip(hull(q.corners), line)
    nonempty = any(value(line, v) > 0 for v in box)
    pieces = []
    for cell in q.cells:
        q.meter.charge(len(q.box)+1)
        full = cell.vertices
        for inequality, _ in q.box:
            full = clip(full, inequality)
        if not full or not member(cell.vertices, center(full)):
            continue
        part = clip(full, line)
        if part:
            mid = center(part)
            real = member(cell.vertices, mid)
            pieces.append((cell.optimum, part, (real, real and value(line, mid) > 0, True)))

    best = [None, None, None]
    for i, p in enumerate(q.candidates):
        ok = [True, True, True]
        for req, strict in p.requirements:
            q.meter.charge()
            minimum = min(value(req, v) for v in box)
            if minimum < 0:
                ok = [False, not nonempty, False]
                break
            if minimum == 0:
                if strict:
                    ok[0] = False
                    if any(value(req, v) == 0 and value(line, v) > 0 for v in box):
                        ok[1] = False
                # At equality a negative direction invalidates every
                # extension, even when this closed side is still feasible.
                if strict or any(value(req, v) < 0 for v in q.corners):
                    ok[2] = False
        scores = [F(0)] * 3
        for optimum, vertices, active in pieces:
            if not any(ok):
                break
            q.meter.charge()
            if optimum is None:
                ok = [valid and not used for valid, used in zip(ok, active)]
                continue
            if not any(valid and used for valid, used in zip(ok, active)):
                continue
            q.meter.charge(len(p.lines))
            gap = max(value(optimum, v) - min(value(s, v) for s in p.lines) for v in vertices)
            for j, used in enumerate(active):
                if used:
                    scores[j] = max(scores[j], gap)
        for j in range(3):
            if ok[j]:
                item = (-scores[j], p.rank, i)
                if best[j] is None or item > best[j]:
                    best[j] = item
    return best


def values(q, item):
    return dict(zip(q.model.names, q.candidates[item[2]].x))


def certify(q, axes, cuts, errors):
    """Prove a global lower bound by monotonicity on either side of each cut."""
    require(isinstance(cuts, dict) and set(cuts) == set(axes), "missing_policy_cut")
    fixed = review_side(q, (F(1), 0, 0))[0]
    base = None if fixed is None else -fixed[0]
    options = {}
    for name in axes:
        axis = "xy".index(name)
        t = signed_cut(cuts[name])
        under, over = errors[name]
        lo, hi = reading_bounds(q, axis, errors[name])
        require(lo <= t <= hi, "policy_cut_outside_box")
        # Project all possible readings onto true states. An observation
        # exactly on the cut is included only on the assigned side.
        left = review_side(q, section(axis, t+under, True))
        right = review_side(q, section(axis, t-over, False))
        choices = []
        for j in (0, 1):
            a, b = left[j], right[1-j]
            if a is not None and b is not None:
                choices.append((max(-a[0], -b[0]), j, a, b))
        score = min(choices)[0] if choices else None
        for required, obstruction in ((t < hi, left[2]), (lo < t, right[2])):
            if required and obstruction is not None:
                require(score is not None and -obstruction[0] >= score, "unproved_policy_bound")
        if choices:
            _, j, a, b = min(choices)
            options[name] = dict(threshold=cuts[name], equal_to="right" if j else "left",
                                 left=values(q, a), right=values(q, b),
                                 worst_regret=exact_text(score))
        else:
            options[name] = None

    valid = [(F(item["worst_regret"]), name) for name, item in options.items() if item]
    result = dict(status="no_policy", fixed=None, alternatives=options)
    if fixed is not None:
        result["fixed"] = dict(values=values(q, fixed), worst_regret=exact_text(base))
        require(valid and all(r <= base for r, _ in valid), "inconsistent_policy_baseline")
    if valid:
        score, name = min(valid)
        use_fixed = base == score
        result.update(status="fixed" if use_fixed else "adaptive",
                      observe=None if use_fixed else name, worst_regret=exact_text(score),
                      improvement=None if base is None else exact_text(base-score))
    q.meter.deadline.check()
    return result


def interval_decision(q, axes, errors, interval):
    """Optimise one action over every state consistent with a partial reading."""
    require(isinstance(interval, (tuple, list)) and len(interval) == 3
            and interval[0] in tuple(axes), "invalid_observation_interval")
    name, a, b = interval
    i = "xy".index(name)
    a, b = _exact(a), _exact(b)
    under, over = errors[name]
    low, high = reading_bounds(q, i, errors[name])
    require(low <= a <= b <= high, "observation_interval_outside_box")
    lo, hi = list(q.corners[0]), list(q.corners[-1])
    lo[i], hi[i] = max(lo[i], a-over), min(hi[i], b+under)
    extra = ((section(i, lo[i], False), False), (section(i, hi[i], True), False))
    narrowed = replace(q, corners=tuple(product(*zip(lo, hi))), box=q.box+extra)
    best = review_side(narrowed, (F(1), 0, 0))[0]
    info = dict(axis=name, reading=[exact_text(a), exact_text(b)],
                true_range=[exact_text(lo[i]), exact_text(hi[i])])
    if best is None:
        return dict(**info, status="abstain", reason="no_common_decision")
    return dict(**info, status="conditional", values=values(q, best), worst_regret=exact_text(-best[0]))


def verify_policy(raw, approval, regions, *, trusted_sha256, lower=("0","0"), upper=("1","1"),
                  axis="auto", x_error=("0","0"), y_error=("0","0"), observation=None,
                  interval=None, missing=False, cancel_event=None):
    require(type(missing) is bool and sum((observation is not None, interval is not None, missing)) <= 1,
            "conflicting_observations")
    q, header, axes, errors = problem(approval, regions, trusted_sha256, lower, upper, axis,
                                      cancel_event, x_error, y_error)
    require(type(raw) is bytes and 0 < len(raw) <= q.meter.limits["max_proof_bytes"],
            "policy_proof_limit")
    try:
        obj = _json(raw)
        require(isinstance(obj, dict) and canonical(obj) == raw and "cuts" in obj,
                "invalid_policy_certificate")
        result = certify(q, axes, obj["cuts"], errors)
        require(raw == canonical(dict(**header, cuts=obj["cuts"], result=result)),
                "policy_binding_mismatch")
        report = dict(verified=True, certificate_sha256=sha256(raw), **obj)
        if missing:
            report["decision"] = (dict(status="fallback", **result["fixed"]) if result["fixed"]
                                  else dict(status="abstain", reason="no_common_decision"))
        elif interval is not None:
            report["decision"] = interval_decision(q, axes, errors, interval)
        elif observation is not None:
            require(result["status"] == "adaptive", "policy_requires_no_observation")
            name = result["observe"]
            i = "xy".index(name)
            x = _exact(observation)
            low, high = reading_bounds(q, i, errors[name])
            require(low <= x <= high, "observation_outside_box")
            rule = result["alternatives"][name]
            t = F(rule["threshold"])
            side = rule["equal_to"] if x == t else ("left" if x < t else "right")
            report["decision"] = dict(axis=name, observed=exact_text(x), side=side, values=rule[side])
        q.meter.deadline.check()
        return report
    except (CapabilityDenied, ValueError, TypeError, KeyError, IndexError, RecursionError):
        raise OptimizationDenied("invalid_policy_proof") from None


def parser(description, checking):
    p = argparse.ArgumentParser(description=description)
    p.add_argument("approval", type=Path)
    p.add_argument("regions", type=Path)
    if checking:
        p.add_argument("certificate", type=Path)
        mode = p.add_mutually_exclusive_group()
        mode.add_argument("--observe", metavar="VALUE")
        mode.add_argument("--interval", nargs=3, metavar=("AXIS","LOW","HIGH"))
        mode.add_argument("--missing", action="store_true")
    else:
        p.add_argument("--out", required=True, type=Path)
    p.add_argument("--trust-sha256", required=True)
    p.add_argument("--lower", nargs=2, default=("0","0"), metavar=("X","Y"))
    p.add_argument("--upper", nargs=2, default=("1","1"), metavar=("X","Y"))
    p.add_argument("--axis", choices=("auto","x","y"), default="auto")
    for name in "xy":
        p.add_argument("--"+name+"-error", nargs=2, default=("0","0"), metavar=("UNDER","OVER"),
                       help="maximum under-reading and over-reading in input units")
    return p


def inputs(args):
    return dict(approval=_read(args.approval, MAX_PLAN), regions=_read(args.regions, MAX_PROOF),
                trusted_sha256=args.trust_sha256, lower=args.lower, upper=args.upper, axis=args.axis,
                x_error=args.x_error, y_error=args.y_error)


def main():
    p = parser(__doc__, True)
    args = p.parse_args()
    try:
        report = verify_policy(_read(args.certificate, MAX_PROOF), observation=args.observe,
                               interval=args.interval, missing=args.missing, **inputs(args))
        print(json.dumps(report, indent=2))
    except (OptimizationDenied, CapabilityDenied, ValueError, OSError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
