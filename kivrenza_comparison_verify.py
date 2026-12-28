"""Independent exact verification of bounded two-group statistical questions.

Does not import the Kivrenza interpreter, front end, or statistical engine.
"""
import argparse
from bisect import bisect_left
import csv
from fractions import Fraction
from hashlib import sha256
import io
import json
from pathlib import Path
import re

FORMAT = "kivrenza.group-comparison/1"
MAX_PROGRAM = 64_000
MAX_CSV = 16_000_000
MAX_EVIDENCE = 1_000_000
MAX_ROWS = 100_000
MAX_TRIAL = 5_000
MAX_MEASURES = 32
MAX_TOKEN = 128
NAME = r"[A-Za-z_][A-Za-z0-9_]*"
LABEL = r'("[^"\n]+"|[A-Za-z0-9_]+)'
DECIMAL = r"[+-]?[0-9]+(?:\.[0-9]+)?"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_limited(path, limit):
    with Path(path).open("rb") as f:
        raw = f.read(limit + 1)
    require(len(raw) <= limit, "input size limit exceeded")
    return raw


def digest(raw):
    return sha256(raw).hexdigest()


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode("ascii")


def seal(payload):
    return canonical(dict(payload, evidence_sha256=digest(canonical(payload)))) + b"\n"


def decimal(token):
    require(len(token) <= MAX_TOKEN and re.fullmatch(DECIMAL, token), "expected a bounded plain decimal")
    return Fraction(token)


def parse_program(raw):
    require(len(raw) <= MAX_PROGRAM, "program size limit exceeded")
    lines = []
    for line in raw.decode("utf-8-sig").splitlines():
        # Quotes protect literal group labels and the source name from comments.
        code = re.sub(r'("(?:\\.|[^"\\])*")|#.*', lambda m: m[1] or "", line).strip()
        if code:
            lines.append(code)
    require(len(lines) in (3, 4), "only a simple CSV question and optional insertion trial are supported")
    source = re.fullmatch(r'from\s+"([A-Za-z0-9_][A-Za-z0-9_ .-]*\.csv)"', lines[0])
    ask = re.fullmatch(rf"ask\s+(.+?)\s+of\s+({NAME})\s+by\s+({NAME})", lines[1])
    question = re.fullmatch(rf"is\s+{LABEL}\s+(below|above)\s+{LABEL}\s*\?", lines[2])
    require(source and ask and question, "unsupported group comparison syntax or CSV name")
    measures = [item.strip() for item in ask[1].split(",")]
    require(1 <= len(measures) <= MAX_MEASURES and len(set(measures)) == len(measures)
            and all(s in ("mean", "median", "min", "max", "sum")
                    or re.fullmatch(r"p[0-9]{1,2}|p100", s) for s in measures),
            "unsupported, duplicate or excessive measures")
    field, group = ask[2], ask[3]
    target, reference = question[1].strip('"'), question[3].strip('"')
    require(field != group and target != reference, "distinct groups and columns required")
    trial = None
    if len(lines) == 4:
        m = re.fullmatch(rf"try\s+up\s+to\s+([0-9]{{1,6}})\s+more\s+at\s+({DECIMAL})", lines[3])
        require(m and int(m[1]) <= MAX_TRIAL, "unsupported or oversized insertion trial")
        trial = {"limit": int(m[1]), "value": str(decimal(m[2]))}
    return source[1], dict(group=group, field=field, target=target, reference=reference,
                           operator="<" if question[2] == "below" else ">",
                           measures=measures, trial=trial)


def source_csv(program, filename):
    """Resolve only a local CSV explicitly named by the supported program."""
    path = Path(program)
    candidate = path.parent / filename
    require(candidate.resolve().parent == path.parent.resolve(), "CSV must be beside the program")
    return candidate


def samples(raw, spec, check=lambda: None):
    require(len(raw) <= MAX_CSV, "CSV size limit exceeded")
    group, field = spec["group"], spec["field"]
    data = {spec["target"]: [], spec["reference"]: []}
    rows = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    header = rows.fieldnames or []
    require(len(set(header)) == len(header) and {group, field} <= set(header), "invalid CSV headers")
    for index, row in enumerate(rows, 1):
        if index % 256 == 1: check()
        require(index <= MAX_ROWS, "CSV row limit exceeded")
        require(None not in row and None not in row.values() and row[group].strip(), "malformed record")
        if row[group] in data:
            data[row[group]].append(decimal(row[field].strip()))
    require(all(data.values()), "both comparison groups require observations")
    return {key: sorted(values) for key, values in data.items()}


class Sample:
    """Sorted expanded sample with exact order statistics, including virtual inserts."""
    def __init__(self, values, inserted=Fraction(0)):
        self.values = values
        self.n = len(values)
        self.total = sum(values, Fraction(0))
        self.inserted = inserted
        self.cut = bisect_left(values, inserted)

    def measure(self, stat, copies=0):
        n = self.n + copies
        total = self.total + copies*self.inserted
        if stat == "sum":
            return total
        if stat == "mean":
            return total/n

        def at(index):
            if index < self.cut:
                return self.values[index]
            if index < self.cut+copies:
                return self.inserted
            return self.values[index-copies]

        q = {"min": 0, "median": 50, "max": 100}.get(stat)
        if q is None:
            q = int(stat[1:])
        rank = Fraction(q*(n-1), 100)
        lo = rank.numerator // rank.denominator
        part = rank-lo
        return at(lo) if part == 0 else at(lo)*(1-part)+at(lo+1)*part


def recompute(program_bytes, csv_bytes, *, check=lambda: None):
    _, spec = parse_program(program_bytes)
    check()
    data = samples(csv_bytes, spec, check)
    a, b = spec["target"], spec["reference"]
    trial = spec["trial"]
    inserted = Fraction(trial["value"]) if trial else Fraction(0)
    left, right = Sample(data[a], inserted), Sample(data[b])

    def holds(x, y):
        return x < y if spec["operator"] == "<" else x > y

    answers = {}
    for stat in spec["measures"]:
        check()
        x, y = left.measure(stat), right.measure(stat)
        result = dict(holds=holds(x, y), values={a: str(x), b: str(y)})
        if trial is not None:
            # Scan every candidate in order instead of relying on the
            # interpreter's analytical/binary-search breakpoint algorithm.
            result["minimum"] = 0 if not result["holds"] else None
            previous = x
            if result["holds"]:
                for k in range(1, trial["limit"]+1):
                    if k % 256 == 1: check()
                    current = left.measure(stat, k)
                    if not holds(current, y):
                        result.update(minimum=k, previous=str(previous), current=str(current),
                                      outcome="tie" if current == y else "reversal")
                        break
                    previous = current
        answers[stat] = result
    return dict(format=FORMAT, program_sha256=digest(program_bytes), csv_sha256=digest(csv_bytes),
                comparison=spec, result=dict(counts={k: len(v) for k,v in data.items()},
                answers=answers, disagreement=len({v["holds"] for v in answers.values()}) > 1))


def verify(blob, program_bytes, csv_bytes):
    require(len(blob) <= MAX_EVIDENCE, "comparison evidence size limit exceeded")
    expected = recompute(program_bytes, csv_bytes)
    # Byte-for-byte canonical comparison rejects resealed lies, duplicate
    # keys, added fields, and bool/int ambiguities without trusting JSON data.
    require(blob == seal(expected), "comparison evidence mismatch: source, CSV or exact result differs")
    return expected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--program", type=Path, required=True)
    parser.add_argument("--csv", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = verify(read_limited(args.evidence, MAX_EVIDENCE),
                        read_limited(args.program, MAX_PROGRAM), read_limited(args.csv, MAX_CSV))
    except (ValueError, OSError, csv.Error, RecursionError) as exc:
        parser.error(str(exc))
    print(f"Verified {len(result['result']['answers'])} exact statistical comparison(s).")
    print(json.dumps(result["result"], indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
