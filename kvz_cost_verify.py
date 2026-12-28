"""Verify a cost-aware measurement order and apply it to live reports."""
import argparse
from fractions import Fraction as F
import json
from pathlib import Path
from secrets import randbelow

from kvz_adaptive_verify import reading_bounds
from kvz_capabilities import CapabilityDenied, canonical, sha256, _json, _read
from kvz_integer_verify import OptimizationDenied, require, _exact, _id, MAX_PLAN, MAX_PROOF
from kvz_regret_verify import derived, exact_text
from kvz_sequential_verify import Span, execute, narrow, plan, problem, stopping


def load_workload(q, errors, raw):
    require(type(raw) is bytes and 0 < len(raw) <= MAX_PLAN, "invalid_workload_size")
    try:
        obj = _json(raw)
    except CapabilityDenied:
        raise OptimizationDenied("invalid_workload_json") from None
    require(isinstance(obj,dict) and set(obj) == {"schema","costs","profiles"}
            and obj["schema"] == "kivrenza.measurement-workload/1", "invalid_workload")
    costs, profiles = obj["costs"], obj["profiles"]
    require(isinstance(costs,dict) and set(costs) == {"x","y"}, "invalid_measurement_costs")
    costs = tuple(_exact(costs[k], nonnegative=True) for k in "xy")
    require(isinstance(profiles,dict) and profiles, "missing_workload_profiles")
    bounds = [Span(*reading_bounds(q,i,errors[i])) for i in (0,1)]
    groups = {}
    for name, rows in sorted(profiles.items()):
        require(_id(name) and isinstance(rows,list) and rows, "invalid_workload_profile")
        counts = {}
        for row in rows:
            q.meter.charge()
            require(isinstance(row,dict) and set(row) == {"x","y","count"}
                    and type(row["count"]) is int and 0 < row["count"] <= 2**63-1,
                    "invalid_workload_row")
            pair = tuple(_exact(row[k]) for k in "xy")
            require(all(domain.contains(z) for domain,z in zip(bounds,pair)), "workload_outside_domain")
            counts[pair] = counts.get(pair,0) + row["count"]
        groups[name] = counts
    return costs, groups


def request(approval, regions, workload, trusted_sha256, max_regret, mode, lower, upper,
            x_error, y_error, cancel_event):
    require(mode in ("single","mixed"), "invalid_cost_mode")
    q, header, target, errors = problem(approval, regions, trusted_sha256, max_regret, lower,
                                       upper, "auto", x_error, y_error, cancel_event)
    costs, groups = load_workload(q, errors, workload)
    del header["first"]
    header.update(schema="kivrenza.measurement-cost/1", mode=mode, workload_sha256=sha256(workload))
    return q, header, target, errors, costs, groups


def costs_for_profiles(q, target, errors, costs, groups, base, spans, conditional):
    """Replay each order. Frequencies affect the bill, never feasibility."""
    cache = {}
    outcomes = {}
    exact = not any(any(pair) for pair in errors)
    fully_feasible = exact and all(c.optimum is not None for c in q.cells)

    def route(i, pair):
        if base["first"] is None:
            return (0, base["fixed"])
        j = 1-i
        if any(s.contains(pair[i]) for s in spans[i]):
            return (1, True)
        # A safe report on the other axis stays safe in the smaller box.
        if fully_feasible or any(s.contains(pair[j]) for s in spans[j]):
            return (2, True)
        key = i, pair[i]
        if key not in cache:
            sub = narrow(q,i,pair[i],errors[i])
            cache[key] = conditional(sub, target, errors, j)
        ranges = cache[key]
        if not ranges:
            return (1, False)
        return (2, any(s.contains(pair[j]) for s in ranges))

    stats, lines = {}, {}
    for name, rows in groups.items():
        total = sum(rows.values())
        summary = {}
        means = []
        resolved = []
        for i in (0,1):
            first = second = early = decided = 0
            for pair,count in rows.items():
                q.meter.charge()
                if (i,pair) not in outcomes:
                    outcomes[i,pair] = route(i,pair)
                n, ok = outcomes[i,pair]
                if i:
                    require(ok == outcomes[0,pair][1], "inconsistent_report_resolution")
                first += count*(n >= 1)
                second += count*(n == 2)
                early += count*(n == 1 and ok)
                decided += count*ok
            mean = (costs[i]*first + costs[1-i]*second)/total
            summary["xy"[i]] = dict(first_readings=first, second_readings=second,
                                    early_decisions=early, mean_cost=exact_text(mean))
            means.append(mean)
            resolved.append(decided)
        require(resolved[0] == resolved[1], "inconsistent_workload_resolution")
        stats[name] = dict(count=total, decided=resolved[0], abstained=total-resolved[0], orders=summary)
        # For probability p of x first, expected cost is intercept+slope*p.
        lines[name] = (means[1], means[0]-means[1])
    return stats, lines


def score(lines, p):
    return max(b+m*p for b,m in lines.values())


def certify(stats, lines, mode, p):
    """Test the proposed optimum using only the active profiles' slopes."""
    require(0 <= p <= 1, "invalid_route_share")
    x_cost, y_cost = score(lines,F(1)), score(lines,F(0))
    best_single = F(x_cost < y_cost)
    worst = score(lines,p)
    active = [name for name,(b,m) in lines.items() if b+m*p == worst]
    if mode == "single":
        require(p == best_single, "suboptimal_single_order")
    else:
        # The left derivative is the least active slope and the right
        # derivative the greatest. Require the leftmost minimiser.
        slopes = [lines[name][1] for name in active]
        require((not p or min(slopes) < 0) and (p == 1 or max(slopes) >= 0),
                "suboptimal_mixed_order")
    for name,(b,m) in lines.items():
        stats[name]["mean_cost"] = exact_text(b+m*p)
    measured = any(s["orders"]["x"]["first_readings"] for s in stats.values())
    return dict(x_share=exact_text(p), worst_mean_cost=exact_text(worst),
                worst_profiles=active, best_single=("x" if best_single else "y") if measured else None,
                single_worst_cost=exact_text(min(x_cost,y_cost)),
                improvement=exact_text(min(x_cost,y_cost)-worst), profiles=stats)


def dispatch(q, target, errors, costs, base, spans, p, ticket, x, y, draw=False):
    size = p.denominator
    require(type(draw) is bool, "invalid_draw_request")
    if draw:
        require(ticket is None and x is None and y is None and size > 1, "draw_before_readings_only")
        ticket = randbelow(size)
    if ticket is not None:
        require(type(ticket) is int and 0 <= ticket < size, "invalid_route_ticket")
    if ticket is None and size > 1:
        require(x is None and y is None, "ticket_required_before_readings")
        return dict(action="route", tickets=size, x_tickets=p.numerator, spent="0")
    name = "x" if (ticket or 0) < p.numerator else "y"
    first = name if base["first"] else None
    selected = dict(base, first=first)
    reports = dict(x=x,y=y)
    for i,k in enumerate("xy"):
        if reports[k] is not None:
            require(Span(*reading_bounds(q,i,errors[i])).contains(_exact(reports[k])),
                    "sequential_report_outside_domain")
    require(first is None or not any(v is not None for v in reports.values())
            or reports[first] is not None, "first_reading_required")
    # Request the first step even if both values were supplied. In
    # particular, do not bill a futile second reading on an abstention.
    step = execute(q, target, errors, selected, spans,
                   x if first == "x" else None, y if first == "y" else None)
    if step["action"] == "observe" and reports[step["axis"]] is not None:
        step = execute(q, target, errors, selected, spans, x, y)
    step["spent"] = exact_text(sum((costs["xy".index(k)] for k in step["used"]), F(0)))
    if step["action"] == "observe":
        step["next_cost"] = exact_text(costs["xy".index(step["axis"])])
    if ticket is not None:
        step["ticket"] = ticket
    return step


def replay(q, target, errors, costs, groups):
    fixed, spans = stopping(q,target,errors,(0,1))
    base = plan(q,"auto",errors,fixed,spans)

    def conditional(sub, goal, bounds, j):
        return stopping(sub,goal,bounds,(j,))[1][j]

    stats, lines = costs_for_profiles(q,target,errors,costs,groups,base,spans,conditional)
    return base, spans, stats, lines


def verify_cost(raw, approval, regions, workload, *, trusted_sha256, max_regret, mode="single",
                lower=("0","0"), upper=("1","1"), x_error=("0","0"), y_error=("0","0"),
                ticket=None, x=None, y=None, draw=False, cancel_event=None):
    q, header, target, errors, costs, groups = request(
        approval, regions, workload, trusted_sha256, max_regret, mode, lower, upper,
        x_error, y_error, cancel_event)
    require(type(raw) is bytes and 0 < len(raw) <= q.meter.limits["max_proof_bytes"], "cost_proof_limit")
    try:
        obj = _json(raw)
        require(isinstance(obj,dict) and canonical(obj) == raw and all(obj.get(k)==v for k,v in header.items()),
                "cost_binding_mismatch")
        p = derived(obj["result"]["x_share"])
        base, spans, stats, lines = replay(q,target,errors,costs,groups)
        result = certify(stats,lines,mode,p)
        require(raw == canonical(dict(**header,result=result)), "cost_proof_mismatch")
        step = dispatch(q,target,errors,costs,base,spans,p,ticket,x,y,draw)
        q.meter.deadline.check()
        return dict(verified=True, certificate_sha256=sha256(raw), **header, result=result, step=step)
    except (CapabilityDenied, KeyError, TypeError, ValueError, RecursionError):
        raise OptimizationDenied("invalid_cost_proof") from None


def parser(description, checking):
    p = argparse.ArgumentParser(description=description)
    for name in ("approval","regions","workload"):
        p.add_argument(name,type=Path)
    if checking:
        p.add_argument("certificate",type=Path)
        routing = p.add_mutually_exclusive_group()
        routing.add_argument("--ticket",type=int)
        routing.add_argument("--draw",action="store_true",help="draw a ticket before taking readings")
        p.add_argument("--x")
        p.add_argument("--y")
    else:
        p.add_argument("--out",required=True,type=Path)
    p.add_argument("--trust-sha256",required=True)
    p.add_argument("--max-regret",required=True)
    p.add_argument("--mode",choices=("single","mixed"),default="single")
    p.add_argument("--lower",nargs=2,default=("0","0"),metavar=("X","Y"))
    p.add_argument("--upper",nargs=2,default=("1","1"),metavar=("X","Y"))
    for name in "xy":
        p.add_argument("--"+name+"-error",nargs=2,default=("0","0"),metavar=("UNDER","OVER"))
    return p


def inputs(args):
    return dict(approval=_read(args.approval,MAX_PLAN), regions=_read(args.regions,MAX_PROOF),
                workload=_read(args.workload,MAX_PLAN), trusted_sha256=args.trust_sha256,
                max_regret=args.max_regret, lower=args.lower, upper=args.upper,
                x_error=args.x_error, y_error=args.y_error, mode=args.mode)


def main():
    p = parser(__doc__,True)
    args = p.parse_args()
    try:
        report = verify_cost(_read(args.certificate,MAX_PROOF),ticket=args.ticket,draw=args.draw,x=args.x,y=args.y,
                             **inputs(args))
        print(json.dumps(report,indent=2))
    except (OptimizationDenied,CapabilityDenied,ValueError,OSError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
