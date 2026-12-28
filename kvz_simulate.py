"""Deterministic what-if analysis with a fixed cohort and exact inputs."""
from fractions import Fraction
import re

from kvz_language import ID, _unknown


def _plan(lines, inputs):
    changes = {}
    while lines:
        n, text = lines.popleft()
        if text == "}":
            break
        match = re.fullmatch(rf"({ID})\s+(rises|falls)\s+([0-9]+(?:\.[0-9]+)?)%", text)
        if not match:
            raise ValueError(f"line {n}: use column rises 10% or column falls 5%")
        name, direction, amount = match.groups()
        if name not in inputs:
            _unknown(name, inputs)
        if name in changes:
            raise ValueError(f"line {n}: change {name} only once")
        pct = Fraction(amount) * (1 if direction == "rises" else -1)
        if pct < -100:
            raise ValueError(f"line {n}: fall exceeds 100%")
        changes[name] = pct
    else:
        raise ValueError("missing closing brace for simulate")
    if not changes:
        raise ValueError("simulate needs at least one percentage change")
    if not lines or lines.popleft()[1] != "compare with original":
        raise ValueError("follow simulate with compare with original")

    def consume(text):
        if lines and lines[0][1] == text:
            lines.popleft()
            return True
        return False

    explain = consume("explain difference")
    visual = consume("visualise impact")
    consume("reveal")
    if lines:
        raise ValueError(f"line {lines[0][0]}: expected optional explain difference, visualise impact, reveal in order")
    return changes, explain, visual


def simulate(lines, rows, columns, formulas, number):
    if not formulas:
        raise ValueError("derive a numeric result before simulate")
    changes, explain, visual = _plan(lines, columns[:len(columns)-len(formulas)])
    target = formulas[-1][0]
    if not rows:
        raise ValueError("simulate needs at least one retained row")
    original = scenario = Fraction(0)
    effects = dict.fromkeys(changes, Fraction(0))
    details = {}
    for row, ids in rows:
        index = ids[0]
        baseline = number(row, target, index)
        adjusted = {k: number(row, k, index)*(1+p/100) for k,p in changes.items()}

        def recompute(overrides):
            current = {**row, **overrides}
            for name, evaluate in formulas:
                current[name] = evaluate(current, index)
            return number(current, target, index)

        changed = recompute(adjusted)
        original += baseline
        scenario += changed
        if explain:
            for key, value in adjusted.items():
                isolated = changed if len(changes) == 1 else recompute({key:value})
                effects[key] += isolated - baseline
        details[str(index)] = dict(original=str(baseline), scenario=str(changed),
                                   delta=str(changed-baseline))
    delta = scenario - original
    report = dict(measure=target, count=len(rows), original=str(original), scenario=str(scenario),
                  delta=str(delta), percent=str(100*delta/original) if original > 0 else None,
                  changes={k:str(p) for k,p in changes.items()}, rows=details, visual=visual)
    if explain:
        report["effects"] = {k:str(v) for k,v in effects.items()}
        report["interaction"] = str(delta-sum(effects.values()))
    if visual:
        low, high = min(0, original, scenario), max(0, original, scenario)
        span = high-low or 1
        report["scale"] = dict(minimum=str(low), maximum=str(high), zero=float(-low/span),
                               original=float(original/span), scenario=float(scenario/span))
    return report
