"""Shared removal grammar and data-independent intermediate representation."""
from dataclasses import asdict, dataclass
import re


class RemovalError(ValueError):
    def __init__(self, line, code, message, hint):
        self.line, self.code, self.hint = line, code, hint
        super().__init__(f"Line {line}: [{code}] {message}. Try: {hint}")


def removal_clause(lines, paired=False, reserved=()):
    """Parse the challenge and its optional identity and retention lines."""
    n, line = lines[0]
    subject = r"the\s+conclusion" if paired else r"[A-Za-z_]\w*"
    match = re.fullmatch(r"challenge\s+(" + subject + r")\s+by\s+removing\s+up\s+to\s+"
                         r"([0-9]+)\s+(records?|people|person)", line)
    if not match or (paired and match[3].startswith("record")):
        example = "the conclusion by removing up to 2 people" if paired else "faster by removing up to 2 records"
        raise RemovalError(n, "R101", "Expected a removal budget", "challenge " + example)
    name, budget, unit = match.groups()
    people = unit in ("person", "people")
    identity = retained = None
    pos = 1
    if people and not paired:
        row, text = lines[pos] if len(lines) > pos else (n+1, "")
        key = re.fullmatch(r"identify\s+people\s+by\s+([A-Za-z_]\w*)", text)
        if not key or key[1] in reserved:
            raise RemovalError(row, "R102", "Use a distinct ID column", "identify people by patient_id")
        identity = key[1]
        pos += 1
    if len(lines) > pos:
        row, text = lines[pos]
        units = "(?:people|person)" if people else "records?"
        rule = re.fullmatch(r"retain\s+at\s+least\s+([1-9][0-9]*)\s+" + units, text)
        if not rule:
            unit = "people" if people else "records"
            raise RemovalError(row, "R103", "Use a positive count matching the removal unit",
                               "retain at least 2 " + unit)
        retained = rule[1]
    if len(lines) > pos+1:
        raise RemovalError(lines[pos+1][0], "R104", "Retention must be last", "remove extra lines")
    return name, budget, identity, retained


@dataclass(frozen=True)
class RemovalPlan:
    file: str
    period: str
    field: str
    identity: str | None
    limit: int
    floor: int
    mode: str
    start: str
    end: str
    operator: str | None = None
    name: str | None = None
    better: str | None = None
    show: bool = False
    explicit_floor: bool = False

    @property
    def columns(self):
        return (self.period, self.field) + ((self.identity,) if self.identity else ())

    def describe(self):
        unit = "people" if self.identity else "records"
        weighting = "equal per matched person" if self.mode == "paired" else "equal per record"
        return dict(schema="kivrenza.removal/1", unit=unit, weighting=weighting,
                    columns=list(self.columns), **asdict(self))


def lower(source):
    p = source.paired
    if p:
        return RemovalPlan(p.file, p.period, p.field, p.identity, p.limit, p.floor,
                           "paired", p.start, p.end, better=p.better, show=p.show,
                           explicit_floor=p.explicit_floor)
    c = source.claim
    if not c or c.strict is None:
        raise ValueError("--ir supports paired and fixed-reference removal programs")
    if c.stat != "mean":
        raise ValueError("challenge requires two means")
    if c.left == c.right or c.group == c.field:
        raise ValueError("Use distinct groups and distinct columns")
    return RemovalPlan(c.file, c.group, c.field, c.identity, int(c.strict), int(c.retained or 1),
                       "fixed-reference", c.right, c.left, operator=c.op, name=c.name,
                       explicit_floor=c.retained is not None)
