"""Find exact extreme paired bills under the frozen measurement policy."""
from fractions import Fraction as F
from itertools import combinations, product

from kvz_adaptive_verify import error_pair, reading_bounds
from kvz_cost_verify import costs_for_profiles
from kvz_integer_verify import _exact, require
from kvz_precision import restrict, violations
from kvz_region_geometry import hull, primitive
from kvz_sequential_verify import Span, complement, narrow, plan, stopping


def gaps_between(points):
    for a, b in zip(points, points[1:]):
        yield (a+b)/2


def report_boundaries(q, target, errors):
    """Supporting lines and vertices of the expanded violation polygons."""
    shifts = list(product(*[(-under, over) for under, over in errors]))
    pieces = list(restrict(q))
    vertices, lines = set(), set()
    for candidate in q.candidates:
        for polygon, _ in violations(q, candidate, target, pieces):
            q.meter.charge(len(polygon)*len(shifts))
            expanded = hull((x+dx, y+dy) for x, y in polygon for dx, dy in shifts)
            vertices.update(expanded)
            if len(expanded) > 1:
                for (x, y), (u, v) in zip(expanded, expanded[1:]+expanded[:1]):
                    lines.add(primitive(((v-y)*x-(u-x)*y, y-v, u-x)))
    return vertices, lines


def slice_samples(q, axis, domains, boundaries):
    """Take each critical coordinate and one representative of each open interval."""
    vertices, lines = boundaries
    domain, other = domains[axis], domains[1-axis]
    cuts = {domain.lo, domain.hi}
    cuts.update(p[axis] for p in vertices if domain.contains(p[axis]))
    graphs = {(F(0), other.lo), (F(0), other.hi)}
    for a, x, y in lines:
        slope, cross = (x, y) if axis == 0 else (y, x)
        if cross:
            graphs.add((-slope/cross, -a/cross))
        elif domain.contains(-a/slope):
            cuts.add(-a/slope)
    q.meter.charge(len(graphs)*(len(graphs)-1)//2)
    for (m, b), (n, c) in combinations(sorted(graphs), 2):
        if m != n:
            coordinate = (c-b)/(m-n)
            if domain.contains(coordinate) and other.contains(m*coordinate+b):
                cuts.add(coordinate)
    ordered = sorted(cuts)
    return sorted(cuts.union(gaps_between(ordered)))


def reading_for(q, target, errors, axis, spans, domains, need_second, boundaries):
    """Return a report with the requested second-reading status if one exists."""
    safe = spans[axis]
    gaps = list(complement(domains[axis], safe))
    if not gaps:
        return domains[axis].lo
    if not safe and (spans[1-axis] or boundaries is None):
        return domains[axis].lo
    if safe and not need_second:
        return sample(safe[0])
    if spans[1-axis] or boundaries is None:
        return sample(gaps[0])

    # The second read is requested exactly when the slice has some safe
    # second report, yet the first report cannot resolve on its own.
    for report in slice_samples(q, axis, domains, boundaries):
        if any(s.contains(report) for s in safe):
            continue
        sub = narrow(q, axis, report, errors[axis])
        if bool(stopping(sub, target, errors, (1-axis,))[1][1-axis]) == need_second:
            return report
    return sample(gaps[0])


def sample(span):
    return span.lo if span.lower_closed else (span.lo+span.hi)/2


def extreme_gap(t, higher, *, max_regret, x_error=("0", "0"), y_error=("0", "0"), **_):
    """Return a concrete allowed pair and the extreme x-first minus y-first bill."""
    for pair, row in t.features.items():
        t.q.meter.charge()
        gap = row["save_y"]-row["save_x"]
        if gap == (t.prices[0] if higher else -t.prices[1]):
            return pair, gap

    q, target = t.q, _exact(max_regret, nonnegative=True)
    errors = (error_pair(x_error), error_pair(y_error))
    domains = tuple(Span(*reading_bounds(q, i, errors[i])) for i in (0, 1))
    fixed, spans = stopping(q, target, errors, (0, 1))
    base = plan(q, "auto", errors, fixed, spans)
    if base["first"] is None:
        return tuple(span.lo for span in domains), F(0)
    fully_feasible = not any(map(any, errors)) and all(c.optimum is not None for c in q.cells)
    boundaries = (None if fully_feasible or (spans[0] and spans[1])
                  else report_boundaries(q, target, errors))
    pair = tuple(reading_for(q, target, errors, i, spans, domains, desired, boundaries)
                 for i, desired in enumerate((higher, not higher)))
    for coordinate in pair:
        _exact(str(coordinate))

    def conditional(sub, goal, bounds, axis):
        return stopping(sub, goal, bounds, (axis,))[1][axis]

    _, lines = costs_for_profiles(q, target, errors, t.prices, {0: {pair: 1}},
                                  base, spans, conditional)
    return pair, lines[0][1]
