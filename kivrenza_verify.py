"""Standalone strict and paired mean evidence checker. Requires only Python 3.10+."""
import argparse
import base64
import csv
from fractions import Fraction
from hashlib import sha256
import io
import json
from pathlib import Path
import re

PAIRED_FORMAT = "kivrenza.paired-mean-removal/1"
FORMAT = "kivrenza.strict-mean-removal/1"
PEOPLE_FORMAT = "kivrenza.strict-mean-removal/3"
RETAINED_FORMAT = "kivrenza.strict-mean-removal/2"


def canonical(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=True, allow_nan=False,
                      separators=(",", ":")).encode("ascii")


def unique_keys(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return obj


def recompute(spec, raw):
    if set(spec) - {"minimum_retained", "identity"} != {"group", "field", "target", "reference", "operator", "limit"}:
        raise ValueError("Unexpected comparison schema")
    group, field = spec["group"], spec["field"]
    a, b, op, limit = spec["target"], spec["reference"], spec["operator"], spec["limit"]
    if (not all(isinstance(v, str) and v for v in (group, field, a, b))
            or group == field or a == b or op not in ("<", ">")
            or type(limit) is not int or limit < 0):
        raise ValueError("Invalid strict comparison")
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    names = reader.fieldnames or []
    if len(names) != len(set(names)) or not {group, field} <= set(names):
        raise ValueError("Invalid CSV headers")
    key = spec.get("identity")
    if "identity" in spec and (not isinstance(key, str) or key not in names
            or not re.fullmatch(r"[A-Za-z_]\w*", key) or key in (group, field)):
        raise ValueError("Invalid identity column")
    people = {}
    target, reference = [], []
    for i, row in enumerate(reader, 1):
        if None in row or None in row.values() or not row[group].strip():
            raise ValueError(f"Invalid record {i}")
        if row[group] not in (a, b):
            continue
        if key:
            label = row[key]
            if not label or label.strip() != label:
                raise ValueError("Invalid person ID")
            if row[group] == a:
                people.setdefault(label, []).append(i)
        token = row[field].strip()
        if not re.fullmatch(r"[+-]?\d+(?:\.\d+)?", token):
            raise ValueError(f"Invalid decimal at record {i}")
        if row[group] == a:
            target.append((Fraction(token), i))
        else:
            reference.append(Fraction(token))
    if not target or not reference:
        raise ValueError("Both comparison groups must be populated")
    floor = spec.get("minimum_retained", 1)
    if type(floor) is not int or not 1 <= floor <= len(target):
        raise ValueError("Invalid minimum retained target count")
    ref = sum(reference) / len(reference)
    before = sum(x for x, _ in target) / len(target)
    direction = 1 if op == "<" else -1
    if (before-ref)*direction >= 0:
        raise ValueError("Initial claim does not hold")

    if key:
        if floor > len(people):
            raise ValueError("Insufficient people")
        values = {i: x for x, i in target}
        # Build the strongest survivor sets first, keeping later rows on ties.
        def rank(rows):
            delta = sum(values[i] for i in rows) - ref * len(rows)
            return direction * delta, rows[0]

        order = sorted(people.values(), key=rank, reverse=True)
        margin = Fraction()
        minimum = tie = None
        for size, rows in enumerate(order, 1):
            margin += rank(rows)[0]
            k = len(order)-size
            if size >= floor and k <= limit:
                if margin > 0:
                    minimum = k
                    tie = None
                elif margin == 0:
                    tie = k
        used = minimum if minimum is not None else min(limit, len(order)-floor)
        survivors = order[:len(order)-used]
        kept = [values[i] for rows in survivors for i in rows]
        removed = [i for rows in reversed(order[len(survivors):]) for i in rows]
        return dict(before=str(before), reference=str(ref), after=str(sum(kept)/len(kept)),
                    target_count=len(target), reference_count=len(reference),
                    minimum=minimum, first_tie=tie, removed=removed,
                    target_people=len(order), remaining_target=len(survivors),
                    remaining_records=len(kept))

    # Build extremal survivor sets from smallest to largest. For each
    # size retain the most favourable observations, breaking ties by
    # retaining later records. Scan every permitted size for minimality.
    ordered = sorted(target, key=lambda pair: (direction*pair[0], pair[1]), reverse=True)
    total = Fraction()
    minimum = tie = None
    for size, (value, _) in enumerate(ordered, 1):
        total += value
        k = len(target) - size
        if k > limit or size < floor:
            continue
        margin = direction * (total - size * ref)
        if margin > 0:
            minimum = k
        elif margin == 0:
            tie = k
    used = minimum if minimum is not None else min(limit, len(target)-floor)
    removed = [i for _, i in reversed(ordered[len(target)-used:])]
    excluded = set(removed)
    after = sum(x for x, i in target if i not in excluded) / (len(target)-used)
    result = dict(before=str(before), reference=str(ref), after=str(after),
                target_count=len(target), reference_count=len(reference),
                minimum=minimum, first_tie=tie, removed=removed)
    if "minimum_retained" in spec:
        result["remaining_target"] = len(target)-used
    return result


def recompute_paired(spec, raw):
    """Rebuild cohort means and scan feasible survivor sets, smallest first."""
    fields = {"identity", "field", "period", "start", "end", "better", "limit", "floor"}
    if not isinstance(spec, dict) or set(spec) != fields:
        raise ValueError("Unexpected paired comparison schema")
    columns = [spec[k] for k in ("period", "field", "identity")]
    start, end = spec["start"], spec["end"]
    limit, floor = spec["limit"], spec["floor"]
    if (not all(isinstance(c, str) and re.fullmatch(r"[A-Za-z_]\w*", c) for c in columns)
            or len(set(columns)) != 3 or start == end
            or not all(isinstance(x, str) and re.fullmatch(r"[\w.-]+", x) for x in (start, end))
            or spec["better"] not in ("higher", "lower")
            or type(limit) is not int or limit < 0 or type(floor) is not int or floor < 1):
        raise ValueError("Invalid paired comparison")

    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    names = reader.fieldnames or []
    if len(names) != len(set(names)) or not set(columns) <= set(names):
        raise ValueError("Invalid paired CSV headers")
    visits = {}
    for i, row in enumerate(reader, 1):
        if None in row or None in row.values() or not row[columns[0]].strip():
            raise ValueError(f"Invalid paired record {i}")
        period, value, person = (row[c] for c in columns)
        if period not in (start, end):
            continue
        if not person or person.strip() != person or not re.fullmatch(r"[+-]?\d+(?:\.\d+)?", value.strip()):
            raise ValueError(f"Invalid paired observation {i}")
        visits.setdefault(person, {}).setdefault(period, []).append(Fraction(value.strip()))

    pairs = []
    start_only = end_only = 0
    for person in sorted(visits):
        periods = visits[person]
        if start not in periods:
            end_only += 1
        elif end not in periods:
            start_only += 1
        else:
            pairs.append(tuple(sum(periods[t])/len(periods[t]) for t in (start, end)))
    n = len(pairs)
    if n < floor:
        raise ValueError("Insufficient matched people")
    delta = (sum(b for a,b in pairs) - sum(a for a,b in pairs))/n
    higher = spec["better"] == "higher"
    improved = sum((b > a if higher else b < a) for a,b in pairs)
    same = sum(a == b for a,b in pairs)
    conclusion = "tie" if not delta else "improved" if (delta > 0) == higher else "worsened"
    result = dict(matched=n, start_only=start_only, end_only=end_only, improved=improved,
                  unchanged=same, worsened=n-improved-same, mean_change=str(delta),
                  conclusion=conclusion, minimum=None, first_tie=None, removed=[],
                  remaining_target=n, current=str(delta))
    if not delta:
        return result

    # Keep the most opposing changes, retaining later pair numbers on ties.
    sign = 1 if delta > 0 else -1
    survivors = sorted(range(n), key=lambda i: (sign*(pairs[i][1]-pairs[i][0]), -i))
    left = right = Fraction()
    smallest = max(floor, n-limit)
    for size, i in enumerate(survivors, 1):
        left += pairs[i][0]
        right += pairs[i][1]
        if size < smallest:
            continue
        change = (right-left)/size
        if size == smallest or sign*change < 0:
            result.update(remaining_target=size, current=str(change))
        if sign*change < 0:
            result.update(minimum=n-size, first_tie=None)
        elif not change:
            result["first_tie"] = n-size
    result["removed"] = [i+1 for i in reversed(survivors[result["remaining_target"]:])]
    return result


def verify(blob, csv_bytes=None, expected_hash=None):
    if expected_hash is not None and sha256(blob).hexdigest() != expected_hash:
        raise ValueError("Package fingerprint mismatch")
    package = json.loads(blob, object_pairs_hook=unique_keys)
    if not isinstance(package, dict) or set(package) != {"payload", "sha256"}:
        raise ValueError("Invalid package")
    payload = package["payload"]
    if sha256(canonical(payload)).hexdigest() != package["sha256"]:
        raise ValueError("Package integrity mismatch")
    required = {"format", "comparison", "result", "csv_sha256"}
    if not isinstance(payload, dict) or set(payload) not in (required, required | {"csv_base64"}):
        raise ValueError("Invalid payload")
    if payload["format"] not in (FORMAT, RETAINED_FORMAT, PEOPLE_FORMAT, PAIRED_FORMAT):
        raise ValueError("Unsupported format")
    if "csv_base64" in payload:
        raw = base64.b64decode(payload["csv_base64"], validate=True)
        if csv_bytes is not None and raw != csv_bytes:
            raise ValueError("Supplied CSV differs from embedded data")
    elif csv_bytes is None:
        raise ValueError("Supply the original CSV with --csv")
    else:
        raw = csv_bytes
    if sha256(raw).hexdigest() != payload["csv_sha256"]:
        raise ValueError("CSV fingerprint mismatch")
    if not isinstance(payload["comparison"], dict):
        raise ValueError("Invalid comparison")
    spec = payload["comparison"]
    if payload["format"] == PAIRED_FORMAT:
        expected = recompute_paired(spec, raw)
    else:
        expected_format = PEOPLE_FORMAT if "identity" in spec else (
            RETAINED_FORMAT if "minimum_retained" in spec else FORMAT)
        if expected_format != payload["format"]:
            raise ValueError("Evidence format and retention rule disagree")
        expected = recompute(payload["comparison"], raw)
    if canonical(expected) != canonical(payload["result"]):
        raise ValueError("Independent replay disagrees with reported evidence")
    return expected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    parser.add_argument("--csv", type=Path)
    parser.add_argument("--sha256", help="trusted fingerprint of the entire file")
    args = parser.parse_args()
    try:
        result = verify(args.package.read_bytes(), args.csv.read_bytes() if args.csv else None,
                        args.sha256)
    except (ValueError, OSError, csv.Error, TypeError, RecursionError) as exc:
        parser.error(str(exc))
    print("Verified paired mean comparison" if "matched" in result else "Verified strict mean comparison")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
