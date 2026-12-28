"""Minimum-cost attacks on a strict mean comparison with a fixed reference."""
from fractions import Fraction
from math import ceil


def challenge(freq, reference, op, limit, low, high, error):
    """Rank changes by exact reduction of the unnormalised strict margin."""
    if low > high or error < 0:
        raise ValueError("Require ordered missing bounds and nonnegative error")
    sign = 1 if op == "<" else -1
    endpoint = high if sign == 1 else low
    n = sum(freq.values())
    total = sum(x * count for x, count in freq.items())
    margin = sign * (reference * n - total)
    bounds = dict(missing_low=str(low), missing_high=str(high), max_error=str(error))
    report = dict(bounds=bounds, edits={}, margin=str(margin), minimum=None,
                  status="holds within limit", tested_edits=0)
    if margin <= 0:
        return dict(report, minimum=0, status="already false", current=str(total/n))

    # If all rows prefer removal, reserve one with the smallest
    # removal gain. It can still be corrected. This preserves at least
    # one original observation without sacrificing a better removal.
    reserve = max(freq) if sign == 1 else min(freq)
    candidates = []
    for x, count in freq.items():
        removal = sign * (reference - x)
        if removal > error:
            take = count - int(x == reserve)
            if take:
                candidates.append((removal, "remove", x, take))
            count -= take
        if error and count:
            candidates.append((error, "correct", x, count))
    added_gain = sign * (endpoint - reference)
    if added_gain > 0:
        candidates.append((added_gain, "add", endpoint, limit))

    remaining = margin
    used = 0
    for gain, action, x, available in sorted(candidates, reverse=True):
        take = min(available, limit-used, ceil(remaining/gain))
        if not take:
            break
        change = {"action": action, "count": take, "value": str(x)}
        if action == "add":
            ds, dn = x, 1
        elif action == "remove":
            ds, dn = -x, -1
        else:
            ds, dn = sign * error, 0
            change["to"] = str(x + ds)
        report["edits"][str(len(report["edits"]))] = change
        total += take * ds
        n += take * dn
        used += take
        remaining -= take * gain
        if remaining <= 0:
            report.update(status="counterexample found", minimum=used,
                          previous=str((total-ds)/(n-dn)),
                          previous_margin=str(remaining+gain),
                          outcome="tie" if not remaining else "reversal")
            break
    report.update(tested_edits=used, current=str(total/n), remaining_margin=str(remaining))
    return report


def replay(freq, edits):
    """Apply a compressed witness to a fresh multiset without expanding counts."""
    original = freq.copy()
    result = freq.copy()
    for edit in edits.values():
        x = Fraction(edit["value"])
        count = edit["count"]
        action = edit["action"]
        if type(count) is not int or count < 1 or action not in ("add", "remove", "correct"):
            raise ValueError("Invalid edit")
        if action != "add":
            original[x] -= count
            if original[x] < 0:
                raise ValueError("Missing original observations")
            result[x] -= count
        if action != "remove":
            result[Fraction(edit.get("to", x))] += count
    if not sum(result.values()):
        raise ValueError("Empty target")
    return sum(x * count for x, count in result.items()) / sum(result.values())


def replay_rows(records, edits):
    """Apply only the named removals to a fresh target, checking each value."""
    remaining = dict(records)
    for edit in edits.values():
        row = edit["record"]
        if (type(row) is not int or row not in remaining or edit["action"] != "remove"
                or edit["count"] != 1 or remaining[row] != Fraction(edit["value"])):
            raise ValueError("Removal does not match the source record")
        del remaining[row]
    if not remaining:
        raise ValueError("Empty target")
    return sum(remaining.values(), Fraction()) / len(remaining)


def reversal(records, reference, op, limit, retained=None):
    """For each size k, removing the k lowest (highest) maximises (minimises) the mean."""
    sign = 1 if op == "<" else -1
    n = len(records)
    total = sum((value for _, value in records), Fraction())
    current = total / n
    if sign * (reference - current) <= 0:
        raise ValueError("A strict reversal needs a claim that initially holds")
    edits = {}
    report = dict(status="no strict reversal within budget", minimum=None,
                  edits=edits, tested_edits=0, current=str(current), first_tie=None,
                  replayed=False)
    floor = 1 if retained is None else retained
    if type(floor) is not int or not 1 <= floor <= n:
        raise ValueError(f"Retained count must be between 1 and {n} target records")
    allowed = min(limit, n-floor)
    if retained is not None:
        report.update(minimum_retained=floor, effective_limit=allowed,
                      status="no strict reversal under the stated constraints")
    ordered = sorted(records, key=lambda pair: (sign * pair[1], pair[0]))
    for k, (row, value) in enumerate(ordered[:allowed], 1):
        previous = current
        total -= value
        current = total / (n-k)
        edits[str(k)] = dict(action="remove", record=row, count=1, value=str(value))
        report.update(tested_edits=k, current=str(current))
        if current == reference and report["first_tie"] is None:
            report["first_tie"] = k
        if sign * (current - reference) > 0:
            report.update(status="strict reversal found", outcome="reversal",
                          minimum=k, previous=str(previous))
            break
    observed = replay_rows(records, edits)
    if observed != current:
        raise ArithmeticError("Source record replay disagrees with search")
    if retained is not None:
        report["remaining_target"] = n - len(edits)
    report["replayed"] = True
    return report


def people_reversal(records, ids, reference, op, limit, retained):
    """Each person contributes an additive signed distance to the fixed threshold."""
    groups = {}
    for row, x in records:
        groups.setdefault(ids[row], []).append((row, x))
    n = len(groups)
    floor = 1 if retained is None else retained
    if type(floor) is not int or not 1 <= floor <= n:
        raise ValueError(f"Retained count must be between 1 and {n} target people")
    sign = 1 if op == "<" else -1
    count = len(records)
    total = sum(x for _, x in records)
    current = total / count
    if sign * (reference-current) <= 0:
        raise ValueError("A strict reversal needs a claim that initially holds")

    def priority(rows):
        gain = sum(sign * (reference-x) for _, x in rows)
        return -gain, rows[0][0]

    allowed = min(limit, n-floor)
    edits = {}
    report = dict(unit="people", target_people=n, minimum_retained=floor,
                  effective_limit=allowed, minimum=None, first_tie=None,
                  status="no strict reversal under the stated constraints", edits=edits)
    used = 0
    for used, rows in enumerate(sorted(groups.values(), key=priority)[:allowed], 1):
        previous = current
        for row, x in rows:
            total -= x
            count -= 1
            edits[str(len(edits)+1)] = dict(action="remove", record=row, count=1,
                                             value=str(x), person_number=used)
        current = total / count
        if current == reference and report["first_tie"] is None:
            report["first_tie"] = used
        if sign * (current-reference) > 0:
            report.update(minimum=used, previous=str(previous),
                          status="strict reversal found", outcome="reversal")
            break
    if replay_rows(records, edits) != current:
        raise ArithmeticError("Person removal replay disagrees with search")
    return dict(report, remaining_target=n-used, remaining_records=count,
                tested_edits=used, current=str(current), replayed=True)
