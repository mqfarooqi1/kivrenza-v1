"""Optimise the axis, continuous threshold and allocations for one observation."""
from fractions import Fraction as F
import json

from kvz_capabilities import CapabilityDenied, canonical
from kvz_integer_verify import OptimizationDenied, require
from kvz_region_geometry import center, clip, hull, member, satisfied, sub, value
from kvz_adaptive_verify import certify, exact_text, inputs, parser, problem, section


def partition(q, axis):
    """Between events the moving cut intersects the same edges and constraints."""
    ticks = {v[axis] for v in q.corners}
    pieces = []
    for cell in q.cells:
        q.meter.charge(4)
        vertices = cell.vertices
        for line, _ in q.box:
            vertices = clip(vertices, line)
        if vertices and member(cell.vertices, center(vertices)):
            ticks.update(v[axis] for v in vertices)
            pieces.append((cell, vertices))
    lo, hi = min(ticks), max(ticks)
    for p in q.candidates:
        for line, _ in p.requirements:
            q.meter.charge()
            slope = line[1+axis]
            if slope:
                for v in (q.corners[0], q.corners[-1]):
                    root = v[axis] - value(line, v)/slope
                    if lo < root < hi:
                        ticks.add(root)
    return sorted(ticks), pieces


def envelopes(q, pieces, axis, t, left, moving=False):
    """Return one upper envelope per feasible allocation on this side."""
    cut = section(axis, t, left)
    corners = clip(hull(q.corners), cut)
    parts = []
    for cell, vertices in pieces:
        q.meter.charge()
        side = clip(vertices, cut)
        if not side or not member(cell.vertices, center(side)):
            continue
        if cell.optimum is None:
            return []
        # Each moving vertex follows a single original edge within this slab.
        anchors = [v for v in vertices if value(cut, v) >= 0] if moving else side
        edges = []
        if moving:
            for a, b in zip(vertices, vertices[1:]+vertices[:1]):
                if (a[axis]-t)*(b[axis]-t) < 0:
                    edges.append((a, b))
        parts.append((cell.optimum, anchors, edges))
    answers = []
    for candidate in q.candidates:
        q.meter.charge(len(candidate.requirements))
        if not all(satisfied(req, v) for v in corners for req in candidate.requirements):
            continue
        # Equal slopes share only their highest intercept.
        forms = {F(0): F(0)}
        for optimum, anchors, edges in parts:
            q.meter.charge(len(candidate.lines))
            for scenario in candidate.lines:
                gap = sub(optimum, scenario)
                for v in anchors:
                    forms[0] = max(forms[0], value(gap, v))
                for a, b in edges:
                    slope = (value(gap,b)-value(gap,a))/(b[axis]-a[axis])
                    # An edge sloping away from the moving maximum is
                    # already covered by its included stationary endpoint.
                    if (left and slope > 0) or (not left and slope < 0):
                        intercept = value(gap,a)-slope*a[axis]
                        forms[slope] = max(forms.get(slope, intercept), intercept)
        answers.append(forms)
    return answers


def meeting(left, right, lo, hi, meter):
    """First cut where one increasing envelope reaches a decreasing one."""
    # For every right line, some left line must reach it. Clamp crossings
    # to the slab. Parallel lines have constant ordering throughout.
    meter.charge(len(left)*len(right))
    cut = lo
    for m, b in right.items():
        first = hi
        for n, a in left.items():
            if n == m:
                if a >= b:
                    first = lo
            else:
                first = min(first, (b-a)/(n-m))
        cut = max(cut, first)
    return cut


def locate(q, axis, error):
    ticks, pieces = partition(q, axis)
    # A measured cut t exposes the left allocation to true coordinates
    # through t+under and the right allocation from t-over onwards.
    under, over = error
    shifts = (under, -over)
    ticks = sorted({event-shift for event in ticks for shift in shifts})

    def side(t, left, moving=False):
        shift = under if left else -over
        forms = envelopes(q, pieces, axis, t+shift, left, moving)
        if moving and shift:
            # Express each moving edge's loss in measured coordinates.
            return [{m: b+m*shift for m, b in f.items()} for f in forms]
        return forms

    i, j = 0, len(ticks)-1
    if j == 0:
        return ticks[0]
    # The best prefix score never decreases. The suffix never increases.
    while j-i > 1:
        k = (i+j)//2
        t = ticks[k]
        a, b = [min((f[0] for f in side(t, left)), default=None)
                for left in (True, False)]
        if a == b:
            return t
        if b is None or (a is not None and a < b):
            i = k
        else:
            j = k
    lo, hi = ticks[i], ticks[j]
    mid = (lo+hi)/2
    left, right = [side(mid, flag, True) for flag in (True, False)]
    if not left:
        return lo if right else mid
    if not right:
        return hi
    # min(left) >= min(right) iff for every left candidate at least
    # one right candidate is no worse. No discretisation of the threshold.
    return max(min(meeting(a, b, lo, hi, q.meter) for b in right) for a in left)


def solve_policy(approval, regions, *, trusted_sha256, lower=("0","0"), upper=("1","1"),
                 axis="auto", x_error=("0","0"), y_error=("0","0"), cancel_event=None):
    q, header, axes, errors = problem(approval, regions, trusted_sha256, lower, upper, axis,
                                      cancel_event, x_error, y_error)
    cuts = {name: exact_text(locate(q, "xy".index(name), errors[name])) for name in axes}
    result = certify(q, axes, cuts, errors)
    raw = canonical(dict(**header, cuts=cuts, result=result))
    require(len(raw) <= q.meter.limits["max_proof_bytes"], "policy_proof_limit")
    q.meter.deadline.check()
    return raw


def main():
    p = parser(__doc__, False)
    args = p.parse_args()
    try:
        raw = solve_policy(**inputs(args))
        with args.out.open("xb") as f:
            f.write(raw)
        print(json.dumps(json.loads(raw)["result"], indent=2))
    except (OptimizationDenied, CapabilityDenied, ValueError, OSError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
