"""Equal-weight changes for people observed in both periods."""
from dataclasses import dataclass
from fractions import Fraction
import re

from kvz_challenge import reversal


@dataclass(frozen=True)
class Paired:
    file: str
    identity: str
    field: str
    period: str
    start: str
    end: str
    better: str
    show: bool
    limit: int
    floor: int
    explicit_floor: bool = False


def parse(lines):
    pending = iter(lines)
    item = next(pending, None)

    def take(pattern, example):
        nonlocal item
        match = item and re.fullmatch(pattern, item[1])
        if not match:
            where = item[0] if item else lines[-1][0]+1
            raise ValueError(f"Line {where}: expected {example}")
        item = next(pending, None)
        return match.groups()

    path, = take(r'from\s+"([^"]+\.csv)"', 'from "paired.csv"')
    key, = take(r"follow\s+people\s+by\s+([A-Za-z_]\w*)", "follow people by patient_id")
    field, period, start, end = take(
        r"compare\s+mean\s+([A-Za-z_]\w*)\s+by\s+([A-Za-z_]\w*)"
        r"\s+between\s+([\w.-]+)\s+and\s+([\w.-]+)",
        "compare mean days by year between 2025 and 2026")
    if len({key, field, period}) < 3 or start == end:
        raise ValueError("Choose three distinct columns and two different periods")
    better, = take(r"(lower|higher)\s+is\s+better", "lower is better or higher is better")
    show = bool(item and re.fullmatch(r"show\s+who\s+improved", item[1]))
    if show:
        item = next(pending, None)
    from kvz_removal import removal_clause, RemovalError
    if not item:
        raise RemovalError(lines[-1][0]+1, "R101", "Missing removal budget",
                           "challenge the conclusion by removing up to 2 people")
    _, limit, _, floor = removal_clause([item, *pending], paired=True)
    return Paired(path, key, field, period, start, end, better, show, int(limit),
                  int(floor or 1), floor is not None)


def analyse(p, rows, number):
    groups = {p.start: {}, p.end: {}}
    for index, period, cell, (key,) in rows:
        if not period.strip():
            raise ValueError(f"Blank period at row {index}")
        if period not in groups:
            continue
        if not key or key != key.strip():
            raise ValueError(f"Blank or padded person ID at row {index}")
        total, count = groups[period].get(key, (Fraction(), 0))
        groups[period][key] = total + number(cell.strip()), count + 1
    before, after = groups.values()
    keys = sorted(before.keys() & after.keys())
    n = len(keys)
    if not n:
        raise ValueError("No people observed in both periods")
    if p.floor > n:
        raise ValueError(f"Only {n} matched people available")

    def mean(group, key):
        total, count = group[key]
        return total/count

    sign = 1 if p.better == "higher" else -1
    changes = [mean(after,k)-mean(before,k) for k in keys]
    delta = sum(changes)/n
    improved = [k for k, x in zip(keys, changes) if sign*x > 0]
    same = changes.count(0)
    report = dict(paired=True, start=p.start, end=p.end, better=p.better,
                  matched=n, start_only=len(before)-n, end_only=len(after)-n,
                  improved=len(improved), unchanged=same, worsened=n-same-len(improved),
                  mean_change=str(delta), limit=p.limit, minimum_retained=p.floor,
                  conclusion="tie" if not delta else "improved" if sign*delta > 0 else "worsened")
    if p.show:
        report["improved_ids"] = improved
    if not delta:
        return dict(report, status="initial tie, no direction to reverse", minimum=None,
                    edits={}, remaining_target=n, current="0", first_tie=None)

    # The two means have the same denominator after each paired deletion.
    search = reversal(list(enumerate(changes, 1)), Fraction(), "<" if delta < 0 else ">",
                      p.limit, p.floor)
    removed = set()
    for edit in search["edits"].values():
        rank = edit.pop("record")
        removed.add(keys[rank-1])
        edit["pair_number"] = rank
    # Replay by recomputing each period separately from the per-ID totals.
    kept = [k for k in keys if k not in removed]
    left, right = [sum(mean(g,k) for k in kept)/len(kept) for g in (before, after)]
    if right-left != Fraction(search["current"]):
        raise ArithmeticError("Paired replay disagrees with search")
    report.update(search)
    return report


def display(r):
    print(f"{r['matched']} matched people | {r['start']} only {r['start_only']} | "
          f"{r['end']} only {r['end_only']}")
    print(f"Mean change {r['mean_change']} ({r['better']} is better) | {r['conclusion']}")
    print(f"Improved {r['improved']} | unchanged {r['unchanged']} | worsened {r['worsened']}")
    if "improved_ids" in r:
        print("Improved IDs", ", ".join(ascii(k) for k in r["improved_ids"]) or "none")
    print(r["status"])
    if r["first_tie"] is not None:
        print(f"Tie after removing {r['first_tie']}")
    if r["minimum"] is not None:
        print(f"Minimum people removed {r['minimum']}")
    print(f"Remaining people {r['remaining_target']} | mean change {r['current']}")
