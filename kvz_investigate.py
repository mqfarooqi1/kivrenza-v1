"""Standardised binary comparisons for retained pipeline records."""
from fractions import Fraction as F
import re

from kvz_effect import standardize
from kvz_language import ID, _unknown

ASSUMPTIONS = {
    "timing": "Adjustment fields must precede exposure. Avoid mediators and colliders.",
    "exchangeability": "Within each group, no unmeasured common cause of exposure and outcome remains.",
    "consistency": "Exposure has a consistent meaning and one record's exposure does not affect another's outcome.",
    "overlap": "Each group needs observations at both exposure levels.",
    "data": "Measurement and selection must not distort the comparison."
}


def _deletions(cells, contrast, count):
    """Reweight the sample and recompute the affected cell for each deletion."""
    lost = 0
    changes = []
    for arms in cells.values():
        size = arms[0][0]+arms[1][0]
        old = F(arms[1][1], arms[1][0]) - F(arms[0][1], arms[0][0])
        other = count*contrast-size*old
        for arm, (n, events) in enumerate(arms):
            if n == 1:
                lost += 1
                continue
            for outcome, frequency in ((0,n-events),(1,events)):
                if frequency:
                    shift = F(events-outcome,n-1) - F(events,n)
                    updated = old + (1 if arm else -1)*shift
                    changes.append((other+(size-1)*updated)/(count-1))
    return dict(lost_overlap=lost, comparable=count-lost,
                minimum=str(min(changes)) if changes else None,
                maximum=str(max(changes)) if changes else None)


def investigate(lines, exposure, outcome, columns, rows):
    def consume(text):
        if lines and lines[0][1] == text:
            lines.popleft()
            return True
        return False

    match = lines and re.fullmatch(rf"consider\s+({ID}(?:\s*,\s*{ID})*)", lines[0][1])
    if not match:
        raise ValueError("specify pre-exposure columns with consider")
    lines.popleft()
    fields = [item.strip() for item in match[1].split(",")]
    names = [exposure, outcome, *fields]
    if len(set(names)) != len(names):
        raise ValueError("use distinct exposure, outcome and adjustment columns")
    for key in names:
        if key not in columns:
            _unknown(key, columns)
    if not consume("compare observed with alternative"):
        raise ValueError("expected compare observed with alternative")
    explain = consume("explain assumptions")
    sensitivity = consume("test sensitivity")
    visual = consume("visualise evidence")
    consume("reveal")
    if lines:
        raise ValueError(f"line {lines[0][0]}: expected explain assumptions, test sensitivity, visualise evidence in order")

    cells = {}
    for row, ids in rows:
        if any(not str(row[k]).strip() for k in names):
            raise ValueError(f"row {ids[0]}: missing investigation field")
        a, y = (str(row[k]).strip() for k in (exposure, outcome))
        if a not in ("0","1") or y not in ("0","1"):
            raise ValueError(f"row {ids[0]}: {exposure} and {outcome} must be binary 0 or 1")
        key = tuple(str(row[k]) for k in fields)
        arm = cells.setdefault(key, [[0,0],[0,0]])[int(a)]
        arm[0] += 1
        arm[1] += int(y)

    report = standardize(cells, "investigate", outcome, exposure, fields)
    report["visual"] = visual
    report["observed"] = str(F(sum(c[0][1]+c[1][1] for c in cells.values()), len(rows)))
    report["unsupported"] = sum(not (c[0][0] and c[1][0]) for c in cells.values())
    if explain:
        report["assumptions"] = ASSUMPTIONS.copy()
    if sensitivity and report["adjusted"] is not None:
        # Additive bias on the contrast scale, not an estimated confounder.
        contrast = F(report["adjusted"])
        report["sensitivity"] = dict(bias_to_tie=str(contrast),
            deletions=_deletions(cells, contrast, len(rows)),
            scenarios={str(pp):str(contrast-F(pp,100)) for pp in (-10,-5,0,5,10)
                       if abs(contrast-F(pp,100)) <= 1})
    return report


def display(r):
    def pct(x):
        return f"{float(F(x)):.2%}"
    def pp(x):
        return "unavailable" if x is None else f"{float(F(x)*100):+.2f} pp"
    print(r["interpretation"])
    print(f"Observed {r['outcome']}: {pct(r['observed'])} | crude gap {pp(r['crude'])}")
    if r["unsupported"]:
        print(f"Insufficient overlap in {r['unsupported']} groups. Difference bounds: "
              f"{pp(r['lower'])} to {pp(r['upper'])}")
    else:
        for arm in ("0","1"):
            rate = r["standardized"+arm]
            bar = "#"*round(32*F(rate)) if r["visual"] else ""
            print(f"Standardised {r['exposure']}={arm}: {pct(rate)} {bar}")
        print(f"Adjusted gap: {pp(r['adjusted'])} | smallest group arm: {r['min_arm_count']}")
        if r["reversal"]:
            print("Adjustment reverses the direction.")
        if "sensitivity" in r:
            d = r["sensitivity"]["deletions"]
            print(f"Single deletion range {pp(d['minimum'])} to {pp(d['maximum'])}. "
                  f"Deletions losing overlap: {d['lost_overlap']}")
            print("Assumed additive bias needed to erase the gap:", pp(r["sensitivity"]["bias_to_tie"]))
            for bias, value in r["sensitivity"]["scenarios"].items():
                print(f"Bias {bias} pp -> adjusted gap {pp(value)}")
    for text in r.get("assumptions", {}).values():
        print("-", text)
