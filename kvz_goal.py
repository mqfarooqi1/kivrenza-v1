"""Exact minimum maximum relative change for a single affine total."""
import ast
import math
from statistics import NormalDist
from fractions import Fraction as F
import re

from kvz_language import ID, _expr, _unknown


def _plan(lines, inputs):
    knobs = []
    limit = confidence = sd = None
    while lines:
        n, line = lines.popleft()
        if line == "}":
            break
        match = re.fullmatch(rf"adjust\s+({ID})", line)
        bound = re.fullmatch(r"limit\s+change\s+to\s+([0-9]+(?:\.[0-9]+)?)%", line)
        level = re.fullmatch(r"confidence\s+([0-9]+(?:\.[0-9]+)?)%", line)
        noise = re.fullmatch(r"uncertainty\s+([0-9]+(?:\.[0-9]+)?)", line)
        if level:
            if confidence is not None:
                raise ValueError(f"line {n}: duplicate confidence")
            confidence = F(level[1])/100
            if confidence < F(1,2) or confidence >= 1 or float(confidence) >= 1:
                raise ValueError("use confidence from 50% to below 100%")
        elif noise:
            if sd is not None:
                raise ValueError(f"line {n}: duplicate uncertainty")
            sd = F(noise[1])
            if sd <= 0:
                raise ValueError("uncertainty must be a positive standard deviation")
        elif match:
            key = match[1]
            if key not in inputs:
                _unknown(key, inputs)
            if key in knobs:
                raise ValueError(f"line {n}: duplicate adjust {key}")
            knobs.append(key)
        elif bound and limit is None:
            limit = F(bound[1])/100
            if limit > 1:
                raise ValueError(f"line {n}: limit must be between 0% and 100%")
        else:
            raise ValueError(f"line {n}: use adjust column and one limit change to N%")
    else:
        raise ValueError("missing closing brace for achieve")
    if not knobs or limit is None:
        raise ValueError("achieve requires at least one adjust and a percentage limit")

    def consume(text):
        if lines and lines[0][1] == text:
            lines.popleft()
            return True
        return False

    if (confidence is None) != (sd is None):
        raise ValueError("specify confidence and uncertainty together")
    safest = consume("find safest solution")
    if safest and sd is None:
        raise ValueError("find safest solution requires confidence and uncertainty")
    if not safest and not consume("find smallest change"):
        raise ValueError("follow achieve with find smallest change or find safest solution")
    explain = consume("explain risks" if sd is not None else "explain solution")
    visual = consume("visualise uncertainty" if sd is not None else "visualise alternatives")
    consume("reveal")
    if lines:
        raise ValueError(f"line {lines[0][0]}: unexpected instruction after goal")
    return knobs, limit, explain, visual, confidence, sd, safest


def _check_affine(expressions, knobs):
    dependent = set(knobs)

    def varies(node):
        if isinstance(node, ast.Name):
            return node.id in dependent
        if isinstance(node, ast.Constant):
            return False
        if isinstance(node, ast.UnaryOp):
            return varies(node.operand)
        if not isinstance(node, ast.BinOp):
            raise ValueError("achieve supports arithmetic derivations only")
        a, b = varies(node.left), varies(node.right)
        if isinstance(node.op, ast.Mult) and a and b:
            raise ValueError("nonlinear goal: cannot multiply two adjustable terms")
        if isinstance(node.op, ast.Div) and b:
            raise ValueError("nonlinear goal: the divisor must stay fixed")
        return a or b

    for name, rhs in expressions:
        if varies(_expr(rhs).tree):
            dependent.add(name)


def solve(lines, header, rows, columns, formulas, expressions, number):
    target, comparison, literal = header
    if not formulas or target != formulas[-1][0]:
        raise ValueError("achieve must target the last derived column")
    knobs, limit, explain, visual, confidence, sd, safest = _plan(lines, columns[:-len(formulas)])
    _check_affine(expressions, knobs)
    if not rows:
        raise ValueError("achieve needs at least one retained row")
    direction = 1 if comparison == ">=" else -1
    threshold = F(literal)

    def total(rates):
        result = F(0)
        for row, ids in rows:
            i = ids[0]
            current = row.copy()
            for key, rate in rates.items():
                current[key] = number(row, key, i) * (1+rate)
            for name, evaluate in formulas:
                current[name] = evaluate(current, i)
            result += number(current, target, i)
        return result

    baseline = sum(number(row, target, ids[0]) for row, ids in rows)
    # Fixed additive normal noise shifts the one-sided target for the mean.
    buffer = F(0) if sd is None else sd*F(str(NormalDist().inv_cdf(float(confidence))))
    required_mean = threshold + direction*buffer
    gap = max(F(0), direction*(required_mean-baseline))
    # With affine response, the change from a unit step is the exact slope.
    slopes = {key: total({key:F(1)})-baseline for key in knobs}
    capacity = sum(map(abs, slopes.values()))
    required = gap/capacity if capacity else None
    feasible = gap <= limit*capacity
    rate = min(limit, required) if required is not None else F(0)
    if safest and capacity:
        rate = limit
    rates = {k: direction*rate*((v>0)-(v<0)) for k,v in slopes.items()}
    achieved = total(rates)
    if achieved != baseline+direction*rate*capacity:
        raise ValueError("goal could not be verified by recomputing the result")
    status = "already met" if not gap else "optimal" if feasible else "infeasible"
    if safest and feasible and rate:
        status = "optimal"
    result = dict(measure=target, comparison=comparison, target=str(threshold),
                  original=str(baseline), count=len(rows), status=status,
                  limit_pct=str(limit*100), total=str(achieved),
                  remaining=str(max(F(0),direction*(required_mean-achieved))),
                  max_change_pct=str(rate*100), explain=explain, visual=visual,
                  adjustments={k:dict(percent=str(r*100),effect=str(r*slopes[k]))
                               for k,r in rates.items()})
    if explain or visual:
        options = {}
        for k,v in slopes.items():
            possible = gap <= limit*abs(v)
            magnitude = min(limit, gap/abs(v)) if v else F(0)
            if safest and v:
                magnitude = limit
            step = direction*magnitude*((v>0)-(v<0))
            options[k] = dict(percent=str(step*100),total=str(baseline+step*v),feasible=possible)
        result["alternatives"] = options
    if sd is not None:
        def profile(mean):
            z = float(direction*(mean-threshold)/sd)
            # Evaluate each tail independently to preserve small probabilities.
            return dict(mean=str(mean), success=math.erfc(-z/math.sqrt(2))/2,
                        failure=math.erfc(z/math.sqrt(2))/2,
                        bound=str(mean-direction*buffer))

        risk = dict(model="fixed Gaussian total", confidence=float(confidence),
                    sd=str(sd), objective="safest" if safest else "smallest",
                    required_mean=str(required_mean), buffer=str(buffer),
                    original=profile(baseline), chosen=profile(achieved),
                    best=profile(baseline+direction*limit*capacity))
        if feasible:
            minimum = required or F(0)
            risk["minimum_pct"] = str(minimum*100)
            risk["minimum"] = profile(baseline+direction*minimum*capacity)
        if explain or visual:
            for option in options.values():
                option["risk"] = profile(F(option["total"]))
        result["risk"] = risk
    if visual and sd is None:
        totals = [baseline, achieved, *(F(o["total"]) for o in options.values())]
        lo, hi = min(F(0), *totals), max(F(0), *totals)
        span = hi-lo or 1
        result["scale"] = dict(minimum=str(lo), maximum=str(hi), zero=float(-lo/span))
        result["bars"] = {str(i):float(x/span) for i,x in enumerate(totals)}
    return result
