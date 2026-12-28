"""Direct standardisation and exact sensitivity to target population weights."""
import csv
import hashlib
import io
import re
from fractions import Fraction as F

NAME = r"[a-zA-Z_]\w*"
SYNTAX = re.compile(
    rf'use\s+"([^"\n]+)"\s+effect\s+({NAME})\s*\{{\s*'
    rf'outcome\s+({NAME})\s+exposure\s+({NAME})\s+'
    rf'adjust\s+by\s+({NAME}(?:\s*,\s*{NAME})*)\s+'
    r'standardize\s+to\s+sample\s+challenge\s+mix\s*\}'
)


def tipping(weights, effects):
    """Find minimum total variation to zero, holding cell contrasts fixed."""
    if (not weights or len(weights) != len(effects) or sum(weights) != 1
            or min(weights) < 0):
        raise ValueError("Invalid target distribution")
    estimate = sum(w * d for w, d in zip(weights, effects))
    sign = -1 if estimate < 0 else 1
    d = [sign * x for x in effects]
    worst = min(d)
    if worst > 0:
        return None, None
    target = d.index(worst)
    witness = list(weights)
    gap = abs(estimate)
    for i in sorted(range(len(d)), key=d.__getitem__, reverse=True):
        if not gap:
            break
        benefit = d[i] - worst
        if not benefit:
            break
        mass = min(weights[i], F(gap) / benefit)
        witness[i] -= mass
        witness[target] += mass
        gap -= benefit * mass
    if gap or sum(witness) != 1 or min(witness) < 0 or sum(
            w * x for w, x in zip(witness, effects)) != 0:
        raise ArithmeticError("Mix witness failed replay")
    return sum(abs(w - v) for w, v in zip(weights, witness)) * F(1, 2), witness


def analyse(match, base):
    filename, name, outcome, exposure, fields = match.groups()
    adjust = [part.strip() for part in fields.split(",")]
    columns = [outcome, exposure, *adjust]
    if len(set(columns)) != len(columns):
        raise ValueError("Use distinct columns for outcome, exposure and adjustment")
    raw = (base / filename).read_bytes()
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    headers = reader.fieldnames or []
    if len(set(headers)) != len(headers) or not set(columns).issubset(headers):
        raise ValueError(f"Expected unique headers including {columns}")
    cells = {}
    for row in reader:
        if None in row or None in row.values() or any(not row[k].strip() for k in columns):
            raise ValueError(f"Missing or malformed data on line {reader.line_num}")
        a, y = row[exposure].strip(), row[outcome].strip()
        if a not in ("0", "1") or y not in ("0", "1"):
            raise ValueError(f"Expected binary 0 or 1 on line {reader.line_num}")
        key = tuple(row[k] for k in adjust)
        counts = cells.setdefault(key, [[0, 0], [0, 0]])[int(a)]
        counts[0] += 1
        counts[1] += int(y)
    return dict(standardize(cells, name, outcome, exposure, adjust),
                csv_sha256=hashlib.sha256(raw).hexdigest())


def standardize(cells, name, outcome, exposure, adjust):
    """Compute contrasts from paired [count, events] summaries per stratum."""
    if not cells:
        raise ValueError("No observations")
    keys = sorted(cells)
    totals = [sum(c[a][0] for c in cells.values()) for a in (0, 1)]
    n = sum(totals)
    rates = [F(sum(c[a][1] for c in cells.values()), totals[a]) if totals[a] else None
             for a in (0, 1)]
    crude = rates[1] - rates[0] if None not in rates else None
    strata = {}
    weights, effects = [], []
    lower = upper = F(0)
    standardized = [F(0), F(0)]
    for i, key in enumerate(keys):
        (n0, y0), (n1, y1) = cells[key]
        weight = F(n0+n1, n)
        cell = dict(labels=dict(zip(adjust, key)), n0=n0, n1=n1, events0=y0, events1=y1,
                    weight=str(weight), difference=None)
        strata[str(i)] = cell
        r0 = F(y0, n0) if n0 else None
        r1 = F(y1, n1) if n1 else None
        if n0:
            cell["rate0"] = str(r0)
        if n1:
            cell["rate1"] = str(r1)
        lower += weight * ((r1 if n1 else 0) - (r0 if n0 else 1))
        upper += weight * ((r1 if n1 else 1) - (r0 if n0 else 0))
        if n0 and n1:
            standardized[0] += weight * r0
            standardized[1] += weight * r1
            weights.append(weight)
            effects.append(r1-r0)
            cell["difference"] = str(r1-r0)
    result = dict(effect=name, outcome=outcome, exposure=exposure, observations=n,
                  strata=strata,
                  crude=str(crude) if crude is not None else None,
                  interpretation="Descriptive contrast; causal assumptions not verified",
                  adjusted=None, mix_distance=None, reversal=None,
                  lower=str(lower), upper=str(upper),
                  min_arm_count=min(c[a][0] for c in cells.values() for a in (0, 1)))
    if len(weights) != len(keys):
        return dict(result, status="insufficient overlap", mix_status="unavailable")
    adjusted = standardized[1] - standardized[0]
    distance, witness = tipping(weights, effects)
    if witness is not None:
        for i, w in enumerate(witness):
            strata[str(i)]["tie_weight"] = str(w)
    return dict(result, status="estimated", standardized0=str(standardized[0]),
                standardized1=str(standardized[1]), adjusted=str(adjusted),
                reversal=crude * adjusted < 0,
                mix_status="no feasible tie" if distance is None else
                           "already tied" if distance == 0 else "tie reachable",
                mix_distance=str(distance) if distance is not None else None)


def display(report):
    def pp(x):
        return "unavailable" if x is None else f"{float(F(x)*100):+.2f} pp"
    print(f"{report['effect']} | {report['outcome']} | {report['observations']} rows")
    print("Crude:", pp(report["crude"]), "| Standardized:", pp(report["adjusted"]))
    for cell in report["strata"].values():
        print(f"  {cell['labels']} n0={cell['n0']} n1={cell['n1']} "
              f"difference={pp(cell['difference'])} weight={cell['weight']} "
              f"tie weight={cell.get('tie_weight', '-')}")
    if report["adjusted"] is None:
        print("Missing-cell bounds:", pp(report["lower"]), "to", pp(report["upper"]))
    if report["reversal"]:
        print("Adjustment reverses the direction.")
    print(report["status"], "|", report["mix_status"])
    if report["mix_distance"] is not None:
        print(f"Minimum population share reallocated to tie: {float(F(report['mix_distance'])):.2%}")
    print(report["interpretation"])
