"""Read-only profiling of retained input rows with bounded diagnostic samples."""
from collections import Counter
from datetime import date
from fractions import Fraction as F
from itertools import combinations
from math import sqrt
import re
from statistics import median

CHECKS = ("discover structure", "detect missing", "identify duplicates",
          "discover relationships", "detect anomalies", "assess quality")
DECIMAL = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)")


def _plan(lines):
    checks = set()
    while lines:
        n, line = lines.popleft()
        if line == "}":
            break
        if line not in CHECKS or line in checks:
            raise ValueError(f"line {n}: expected a distinct profile check from {', '.join(CHECKS)}")
        checks.add(line)
    else:
        raise ValueError("missing closing brace for understand data")
    if not checks:
        raise ValueError("specify at least one profile check")

    def consume(text):
        if lines and lines[0][1] == text:
            lines.popleft()
            return True
        return False

    explain = consume("explain findings")
    suggest = consume("suggest improvements")
    visual = consume("visualise profile")
    consume("reveal")
    if lines:
        raise ValueError(f"line {lines[0][0]}: expected explain findings, suggest improvements, visualise profile in order")
    return checks, explain, suggest, visual


def _sample(indices):
    return ", ".join(str(i) for i in sorted(indices)[:10])


def _kind(v):
    if isinstance(v,F):
        return "number"
    v = v.strip()
    if DECIMAL.fullmatch(v):
        return "number"
    if re.fullmatch(r"\d{4}-\d\d(?:-\d\d)?",v):
        try:
            date.fromisoformat(v+"-01" if len(v)==7 else v)
            return "month" if len(v)==7 else "date"
        except ValueError:
            return "invalid date"
    return "text"


def _calendar(values,kind):
    serials = set()
    for token in values:
        d = date.fromisoformat(token.strip()+("-01" if kind=="month" else ""))
        serials.add(d.year*12+d.month-1 if kind=="month" else d.toordinal())
    ordered = sorted(serials)
    examples = []
    for a,b in zip(ordered,ordered[1:]):
        for i in range(a+1,min(b,a+11)):
            examples.append(f"{i//12:04}-{i%12+1:02}" if kind=="month" else date.fromordinal(i).isoformat())
            if len(examples)==10:
                break
        if len(examples)==10:
            break
    return dict(gaps=ordered[-1]-ordered[0]+1-len(ordered),examples=", ".join(examples))


def _pearson(x,y,ids):
    n = len(ids)
    if n < 4:
        return None
    sx = sum(x[i] for i in ids)
    sy = sum(y[i] for i in ids)
    xx = n*sum(x[i]**2 for i in ids)-sx*sx
    yy = n*sum(y[i]**2 for i in ids)-sy*sy
    xy = n*sum(x[i]*y[i] for i in ids)-sx*sy
    if not xx or not yy:
        return None
    return (-1 if xy<0 else 1)*sqrt(float(xy*xy/(xx*yy)))


def analyse(lines, rows, columns):
    checks, explain, suggest, visual = _plan(lines)
    if not rows:
        raise ValueError("profile needs at least one retained record")
    report = dict(count=len(rows), fields={}, explain=explain, visual=visual)
    tips, numbers, flags = {}, {}, {}
    blanks = 0
    for key in columns:
        data = {ids[0]:row[key] for row,ids in rows}
        missing = {i for i,v in data.items() if not str(v).strip()}
        blanks += len(missing)
        present = {i:v for i,v in data.items() if i not in missing}
        kinds = {i:_kind(v) for i,v in present.items()}
        counts = Counter(present.values())
        identifier = key.lower()=="id" or key.lower().endswith("_id") or any(
            re.fullmatch(r"0[0-9]+",str(v).strip()) for v in counts)
        types = set(kinds.values())
        kind = "empty" if not types else "identifier" if identifier else (
            next(iter(types)) if len(types)==1 else "mixed")
        info = dict(kind=kind, distinct=len(counts))
        report["fields"][key] = info
        if "detect missing" in checks:
            info.update(missing=len(missing), missing_rows=_sample(missing))
            if missing:
                tips["missing"] = "Review blank cells before filtering or filling them. Zero and NA are retained."
        if "identify duplicates" in checks and identifier:
            repeated = [i for i,v in present.items() if counts[v]>1]
            info.update(repeated=len(repeated),repeated_rows=_sample(repeated))
            if repeated:
                tips["keys"] = "Check whether repeated IDs represent valid multiple events before enforcing uniqueness."
        if kind=="mixed" or "invalid date" in types:
            info["types"] = dict(Counter(kinds.values()))
            info["invalid_dates"] = _sample(i for i,t in kinds.items() if t=="invalid date")
            tips["mixed"] = "Inspect mixed formats and invalid calendar values before conversion."
        if kind in ("date","month") and "discover structure" in checks:
            info.update(_calendar(counts,kind))
            if info["gaps"]:
                tips["calendar"] = "Confirm the expected reporting calendar before treating absent dates as missing observations."
        if kind != "number":
            continue
        values = {i:F(v) for i,v in present.items()}
        ordered = sorted(values.values())
        if "discover structure" in checks:
            info.update(minimum=str(ordered[0]),median=str(median(ordered)),maximum=str(ordered[-1]))
        flagged = set()
        if "detect anomalies" in checks and len(values)>=8:
            half = len(values)//2
            q1,q3 = median(ordered[:half]),median(ordered[-half:])
            width = F(3,2)*(q3-q1)
            flagged = {i for i,v in values.items() if v<q1-width or v>q3+width}
            info.update(outliers=len(flagged),outliers_rows=_sample(flagged),
                        lower=str(q1-width),upper=str(q3+width))
            if flagged:
                tips["outliers"] = "Verify flagged values against the source. Extreme observations may be legitimate."
        if "discover relationships" in checks:
            if len(numbers)>=12:
                raise ValueError("relationship discovery supports up to 12 numeric fields. Omit discover relationships for wider data.")
            numbers[key],flags[key] = values,flagged

    if "identify duplicates" in checks:
        seen, extra = {}, {}
        for row,ids in rows:
            token = tuple(row[k] for k in columns)
            if token in seen:
                extra[str(ids[0])] = seen[token]
            else:
                seen[token] = ids[0]
        report["duplicates"] = dict(extra=len(extra), examples=dict(list(extra.items())[:10]))
        if extra:
            tips["duplicates"] = "Check repeated records before aggregating. No records were removed."
    if "assess quality" in checks:
        total = len(rows)*len(columns)
        report["quality"] = dict(cells=total,blank=blanks,completeness=(total-blanks)/total)
    if "discover relationships" in checks:
        pairs = {}
        for a,b in combinations(numbers,2):
            x,y = numbers[a],numbers[b]
            ids = x.keys() & y.keys()
            r = _pearson(x,y,ids)
            pair = dict(left=a,right=b,count=len(ids),correlation=r)
            if "detect anomalies" in checks:
                excluded = ids & (flags[a]|flags[b])
                reduced = _pearson(x,y,ids-excluded)
                pair.update(excluded=len(excluded),excluded_rows=_sample(excluded),without_flags=reduced,
                            reversal=r is not None and reduced is not None and r*reduced<0)
                if pair["reversal"]:
                    tips["reversal"] = "The correlation changes sign without flagged values. Investigate both estimates before drawing conclusions."
            pairs[str(len(pairs))] = pair
        report["pairs"] = pairs
    if suggest:
        report["suggestions"] = tips
    return report


def display(p):
    print(f"{p['count']} rows | {len(p['fields'])} columns")
    if "quality" in p:
        q = p["quality"]
        print(f"Cell completeness: {q['completeness']:.2%} | {q['blank']} blanks")
    if "duplicates" in p:
        print("Extra identical records:",p["duplicates"]["extra"])
        for i,first in p["duplicates"]["examples"].items():
            print(f"  Row {i} repeats row {first}")
    for name,c in p["fields"].items():
        print(f"{name} | {c['kind']} | {c['distinct']} distinct")
        for field, label in (("missing","Missing"),("repeated","Repeated IDs"),("outliers","Outliers")):
            if c.get(field):
                print(f"  {label}: {c[field]} | rows {c[field+'_rows']}")
        if c.get("gaps"):
            print(f"  Calendar gaps: {c['gaps']} | {c['examples']}")
        if c.get("types"):
            print("  Value types:",c["types"])
        if "median" in c:
            print(f"  Min {c['minimum']} | median {c['median']} | max {c['maximum']}")
    for pair in p.get("pairs",{}).values():
        def score(v):
            return "unavailable" if v is None else f"{v:+.3f}"
        print(f"{pair['left']} vs {pair['right']} | {pair['count']} pairs | Pearson r {score(pair['correlation'])}")
        if pair.get("excluded"):
            print(f"  Without rows {pair['excluded_rows']}: {score(pair['without_flags'])}")
    if p["explain"]:
        print("Row samples show up to 10 records. Correlation uses complete pairs. Flags do not remove rows.")
    for text in p.get("suggestions",{}).values():
        print("-",text)
