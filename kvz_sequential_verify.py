"""Verify exact stopping ranges and apply a two-reading decision plan."""
import argparse
from dataclasses import dataclass, replace
from fractions import Fraction as F
from itertools import product
import json
from pathlib import Path

from kvz_adaptive_verify import error_pair, reading_bounds, review_side, section, values
from kvz_capabilities import CapabilityDenied, canonical, sha256, _json, _read
from kvz_integer_verify import OptimizationDenied, require, _exact, MAX_PLAN, MAX_PROOF
from kvz_region_geometry import neg, possible, sub, value
from kvz_regret_verify import prepare, exact_text


@dataclass(frozen=True)
class Span:
    lo: F
    hi: F
    lower_closed: bool = True
    upper_closed: bool = True

    def exists(self):
        return self.lo < self.hi or (self.lo == self.hi and self.lower_closed and self.upper_closed)

    def contains(self, x):
        return ((self.lo < x or (self.lo == x and self.lower_closed))
                and (x < self.hi or (x == self.hi and self.upper_closed)))

    def record(self):
        return dict(lower=exact_text(self.lo), upper=exact_text(self.hi),
                    lower_closed=self.lower_closed, upper_closed=self.upper_closed)


def union(spans):
    result = []
    for s in sorted(spans, key=lambda v: (v.lo, not v.lower_closed)):
        if not s.exists():
            continue
        if result:
            last = result[-1]
            if s.lo < last.hi or (s.lo == last.hi and (last.upper_closed or s.lower_closed)):
                end = max(last.hi, s.hi)
                result[-1] = Span(last.lo, end, last.lower_closed, last.contains(end) or s.contains(end))
                continue
        result.append(s)
    return result


def complement(bounds, forbidden):
    start, closed = bounds.lo, True
    for s in union(forbidden):
        gap = Span(start, s.lo, closed, not s.lower_closed)
        if gap.exists():
            yield gap
        start, closed = s.hi, not s.upper_closed
    gap = Span(start, bounds.hi, closed, True)
    if gap.exists():
        yield gap


def problem(approval, regions, trusted_sha256, max_regret, lower, upper, first,
            x_error, y_error, cancel_event):
    require(first in ("auto","x","y"), "invalid_first_axis")
    target = _exact(max_regret, nonnegative=True)
    errors = (error_pair(x_error), error_pair(y_error))
    q = prepare(approval, regions, trusted_sha256, lower, upper, "1/1000", cancel_event)
    header = dict(q.header, schema="kivrenza.sequential/1", first=first,
                  max_regret=exact_text(target), x_error=list(map(exact_text, errors[0])),
                  y_error=list(map(exact_text, errors[1])))
    del header["tolerance"]
    return q, header, target, errors


def conditions(vertices):
    """Represent a map cell by exact equalities and strict inequalities."""
    if len(vertices) == 1:
        for i, z in enumerate(vertices[0]):
            yield section(i, z, True), False
            yield section(i, z, False), False
        return
    for a, b in zip(vertices, vertices[1:]+vertices[:1]):
        dx, dy = b[0]-a[0], b[1]-a[1]
        yield (dy*a[0]-dx*a[1], -dy, dx), len(vertices) > 2
    if len(vertices) == 2:
        a, b = vertices
        i = 0 if a[0] != b[0] else 1
        yield section(i, min(a[i], b[i]), False), True
        yield section(i, max(a[i], b[i]), True), True


def eliminate(rows, axis, bounds, error, meter):
    """Fourier-Motzkin elimination of the unobserved true coordinate."""
    lower, upper, direct = [], [], []
    for line, strict in rows:
        a, b, c = line[0], line[axis+1], line[2-axis]
        if c:
            (lower if c > 0 else upper).append((a, b, c, strict))
        else:
            direct.append((a,b,strict))
    meter.charge(1 + len(lower)*len(upper))
    for a,b,c,s in lower:
        for d,e,f,t in upper:
            direct.append((c*d-f*a, c*e-f*b, s or t))
    lo, hi = bounds
    lc = hc = True
    for a,b,strict in direct:
        if not b:
            if a < 0 or (not a and strict):
                return None
            continue
        z = -a/b
        if b > 0 and z >= lo:
            lc = not strict and (z > lo or lc)
            lo = z
        if b < 0 and z <= hi:
            hc = not strict and (z < hi or hc)
            hi = z
        if lo > hi or (lo == hi and not (lc and hc)):
            return None
    # Test emptiness before expanding, so an impossible true state
    # cannot become a real observation through nonzero sensor error.
    return Span(lo-error[0], hi+error[1], lc, hc)


def violation_rows(q, p, target, cells):
    for line, strict in p.requirements:
        yield q.box + ((neg(line), not strict),)
    for cell, rows in cells:
        q.meter.charge(len(p.lines))
        for scenario in p.lines:
            a,b,c = sub(cell.optimum, scenario)
            excess = (a-target,b,c)
            if any(value(excess, v) > 0 for v in cell.vertices):
                yield rows + ((excess, True),)


def stopping(q, target, errors, axes):
    cells = [(c, q.box + tuple(conditions(c.vertices))) for c in q.cells if c.optimum is not None]
    safe = {i:[] for i in axes}
    fixed = False
    for p in q.candidates:
        blocked = {i:[] for i in axes}
        for rows in violation_rows(q, p, target, cells):
            for i in axes:
                bounds = q.corners[0][i], q.corners[-1][i]
                span = eliminate(rows, i, bounds, errors[i], q.meter)
                if span is not None:
                    blocked[i].append(span)
        if not blocked[axes[0]]:
            fixed = True
        for i in axes:
            domain = Span(*reading_bounds(q, i, errors[i]))
            safe[i].extend(complement(domain, blocked[i]))
    return fixed, {i:union(safe[i]) for i in axes}


def describe(q, errors, i, spans):
    bounds = Span(*reading_bounds(q, i, errors[i]))
    gaps = list(complement(bounds, spans))
    length = bounds.hi-bounds.lo
    fraction = sum((s.hi-s.lo for s in spans), F(0))/length if length else F(bool(spans))
    return dict(stop=[s.record() for s in spans], unresolved=[s.record() for s in gaps],
                coverage=exact_text(fraction), complete=not gaps)


def plan(q, first, errors, fixed, spans):
    options = {"xy"[i]: describe(q, errors, i, spans[i]) for i in (0,1)}
    feasible = any(c.optimum is not None and possible(c.vertices, q.box, q.meter)
                   for c in q.cells)
    if fixed or not feasible:
        chosen = None
    elif first == "auto":
        chosen = max(options, key=lambda k: (options[k]["complete"], F(options[k]["coverage"])))
    else:
        chosen = first
    return dict(first=chosen, fixed=fixed, axes=options)


def narrow(q, axis, report, error):
    lo, hi = list(q.corners[0]), list(q.corners[-1])
    lo[axis] = max(lo[axis], report-error[1])
    hi[axis] = min(hi[axis], report+error[0])
    box = tuple((section(i, endpoint, left), False)
                for i in (0,1) for endpoint,left in ((lo[i],False),(hi[i],True)))
    return replace(q, corners=tuple(product(*zip(lo,hi))), box=box)


def decide(q, target, history):
    best = review_side(q, (F(1),0,0))[0]
    if best is None or -best[0] > target:
        return None
    return dict(action="decide", used=history, values=values(q,best), worst_regret=exact_text(-best[0]))


def execute(q, target, errors, result, spans, x, y):
    reports = {}
    for i, raw in enumerate((x,y)):
        if raw is not None:
            z = _exact(raw)
            require(Span(*reading_bounds(q,i,errors[i])).contains(z), "sequential_report_outside_domain")
            reports["xy"[i]] = z
    first = result["first"]
    if first is None:
        if not result["fixed"]:
            return dict(action="abstain", used={}, reason="no_feasible_state")
        answer = decide(q, target, {})
        require(answer is not None, "invalid_fixed_stop")
        return answer
    require(not reports or first in reports, "first_reading_required")
    if not reports:
        return dict(action="observe", axis=first, used={})
    i = "xy".index(first)
    j = 1-i
    second = "xy"[j]
    history = {first:exact_text(reports[first])}
    narrowed = narrow(q, i, reports[first], errors[i])
    answer = decide(narrowed, target, history)
    require((answer is not None) == any(s.contains(reports[first]) for s in spans[i]),
            "inconsistent_first_stop")
    if answer is not None:
        return answer
    if second not in reports:
        _, next_spans = stopping(narrowed, target, errors, (j,))
        if not next_spans[j]:
            return dict(action="abstain", used=history, reason="second_reading_cannot_help")
        return dict(action="observe", axis=second, used=history,
                    remaining=describe(narrowed, errors, j, next_spans[j]))
    history[second] = exact_text(reports[second])
    final = narrow(narrowed, j, reports[second], errors[j])
    return decide(final, target, history) or dict(action="abstain", used=history,
                                                reason="target_not_met")


def verify_sequential(raw, approval, regions, *, trusted_sha256, max_regret, first="auto",
                      lower=("0","0"), upper=("1","1"), x_error=("0","0"), y_error=("0","0"),
                      x=None, y=None, cancel_event=None):
    q, header, target, errors = problem(approval, regions, trusted_sha256, max_regret, lower,
                                        upper, first, x_error, y_error, cancel_event)
    require(type(raw) is bytes and 0 < len(raw) <= q.meter.limits["max_proof_bytes"],
            "sequential_proof_limit")
    fixed, spans = stopping(q, target, errors, (0,1))
    result = plan(q, first, errors, fixed, spans)
    require(canonical(dict(**header, result=result)) == raw, "sequential_proof_mismatch")
    step = execute(q, target, errors, result, spans, x, y)
    q.meter.deadline.check()
    return dict(verified=True, certificate_sha256=sha256(raw), **header, result=result, step=step)


def parser(description, checking):
    p = argparse.ArgumentParser(description=description)
    p.add_argument("approval", type=Path)
    p.add_argument("regions", type=Path)
    if checking:
        p.add_argument("certificate", type=Path)
        p.add_argument("--x")
        p.add_argument("--y")
    else:
        p.add_argument("--out", required=True, type=Path)
    p.add_argument("--trust-sha256", required=True)
    p.add_argument("--max-regret", required=True)
    p.add_argument("--first", choices=("auto","x","y"), default="auto")
    p.add_argument("--lower", nargs=2, default=("0","0"), metavar=("X","Y"))
    p.add_argument("--upper", nargs=2, default=("1","1"), metavar=("X","Y"))
    for name in "xy":
        p.add_argument("--"+name+"-error", nargs=2, default=("0","0"), metavar=("UNDER","OVER"))
    return p


def inputs(args):
    return dict(approval=_read(args.approval, MAX_PLAN), regions=_read(args.regions, MAX_PROOF),
                trusted_sha256=args.trust_sha256, lower=args.lower, upper=args.upper, first=args.first,
                max_regret=args.max_regret, x_error=args.x_error, y_error=args.y_error)


def main():
    p = parser(__doc__, True)
    args = p.parse_args()
    try:
        report = verify_sequential(_read(args.certificate, MAX_PROOF), x=args.x, y=args.y, **inputs(args))
        print(json.dumps(report, indent=2))
    except (OptimizationDenied, CapabilityDenied, ValueError, OSError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
