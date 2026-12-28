"""Source-only routing shared by execution, adapters and evidence export."""
import re
from dataclasses import dataclass
from typing import NamedTuple, TYPE_CHECKING

if TYPE_CHECKING:
    from kvz_paired import Paired

from kvz_removal import lower, removal_clause
from kvz_source import classify, statements, TOKEN


GRAMMAR = re.compile(r"""
 use\s+"([^"\n]+)"\s+
 group\s+by\s+([a-zA-Z_]\w*)\s+
 claim\s+([a-zA-Z_]\w*)\s*\{\s*
 (mean|median|min|max|sum|p[0-9]{1,2}|p100)\s*\(\s*([a-zA-Z_]\w*)\s*\[\s*"([^"\n]+)"\s*\]\s*\)
 \s*([<>])\s*
 \4\s*\(\s*\5\s*\[\s*"([^"\n]+)"\s*\]\s*\)\s*\}
 \s*(?:breakpoint\s+\3\s*\{\s*
 add\s+up\s+to\s+(\d+)\s+records\s+at\s+([+-]?\d+(?:\.\d+)?)\s*\}
 | challenge\s+\3\s*\{\s*
 missing\s+between\s+([+-]?\d+(?:\.\d+)?)\s+and\s+([+-]?\d+(?:\.\d+)?)\s+
 measurement\s+error\s+up\s+to\s+([+-]?\d+(?:\.\d+)?)\s+
 allow\s+removal\s+budget\s+(\d+)\s+records\s*\}
 | challenge\s+\3\s*\{\s*allow\s+removal\s+budget\s+(\d+)\s+(?:people\s+identify\s+people\s+by\s+(?P<identity>[A-Za-z_]\w*)|records)(?:\s+retain\s+at\s+least\s+([1-9][0-9]*)\s+(?(identity)people|records?))?\s*\}
   \s+show\s+first\s+reversal\s+replay\s+reversal)
""", re.X)


class Claim(NamedTuple):
    file: str
    group: str
    name: str
    stat: str
    field: str
    left: str
    op: str
    right: str
    limit: str | None
    value: str | None
    low: str | None
    high: str | None
    error: str | None
    budget: str | None
    strict: str | None
    identity: str | None = None
    retained: str | None = None


@dataclass(frozen=True)
class Source:
    form: str
    text: str
    claim: Claim | None = None
    question: tuple | None = None
    effect: re.Match | None = None
    paired: "Paired | None" = None

    def columns(self):
        if self.paired or (self.claim and self.claim.strict is not None):
            return lower(self).columns
        if self.question:
            q = self.question
            return (q[1], q[2], *q[8])
        if self.claim:
            c = self.claim
            return (c.group, c.field, c.identity) if c.identity else (c.group, c.field)
        raise ValueError("Expected a breakpoint or challenge claim")


def parse_source(text):
    text = text.removeprefix("\ufeff")
    form = classify(text)
    if form == "question":
        from kvz_ask import parse_lines
        lines = list(statements(text))
        if len(lines) > 1 and re.match(r"follow\b", lines[1][1]):
            from kvz_paired import parse
            return Source("paired", text, paired=parse(lines))
        for i, (n, line) in enumerate(lines):
            if not re.match(r"challenge\b", line):
                continue
            if i != 3:
                raise ValueError(f"Line {n}: put challenge directly after the comparison without within, explore or try")
            path, group, field, stats, left, op, right, *_ = parse_lines(lines[:3])
            if stats != ["mean"]:
                raise ValueError(f"Line {lines[1][0]}: use ask mean alone for a removal challenge")
            if group == field or left == right:
                raise ValueError(f"Line {n}: choose distinct columns and two different groups")
            name, budget, identity, retained = removal_clause(lines[i:], reserved=(group, field))
            return Source(form, text, claim=Claim(path, group, name, "mean", field, left,
                          op, right, None, None, None, None, None, None, budget, identity, retained))
        return Source(form, text, question=parse_lines(lines))
    if form == "data":
        from kvz_effect import SYNTAX
        code = "\n".join(line for _, line in statements(text))
        match = GRAMMAR.fullmatch(code)
        if match:
            claim = Claim(*match.groups())
            if claim.identity in (claim.group, claim.field):
                raise ValueError("Use a distinct ID column")
            return Source(form, text, claim=claim)
        return Source(form, text, effect=SYNTAX.fullmatch(code))
    return Source(form, text)


def inspect_source(text):
    """Describe routing and structure without reading data or resolving imports."""
    parsed = parse_source(text)
    lines = list(statements(parsed.text))
    if not lines:
        raise ValueError("No statements to inspect")
    stack, depth = [], 0
    for n, line in lines:
        if '"' in TOKEN.sub("", line):
            raise ValueError(f"Line {n}: unterminated quoted text")
        for token in TOKEN.finditer(line):
            if token[0] == "{":
                stack.append(n)
                depth = max(depth, len(stack))
            elif token[0] == "}":
                if not stack:
                    raise ValueError(f"Line {n}: unexpected closing brace")
                stack.pop()
    if stack:
        raise ValueError(f"Line {stack[-1]}: missing closing brace")
    result = dict(form=parsed.form, first_line=lines[0][0], code_lines=len(lines),
                  block_depth=depth, scope="source structure only")
    if parsed.paired:
        result.update(columns=parsed.columns(), unit="matched people",
                      minimum_retained=parsed.paired.floor, evidence=True)
    elif parsed.claim:
        c = parsed.claim
        kind = "reversal" if c.strict is not None else "challenge" if c.budget is not None else "breakpoint"
        if c.identity:
            result.update(unit="people", identity=c.identity)
        if c.retained:
            result["minimum_retained"] = int(c.retained)
        result.update(form=kind, columns=parsed.columns(), statistic=c.stat,
                      evidence=kind == "reversal" and c.file.lower().endswith(".csv") and c.stat == "mean")
    elif parsed.question:
        result.update(columns=parsed.columns())
    elif parsed.effect:
        result.update(form="effect")
    elif parsed.form == "data":
        raise ValueError("Expected a complete claim or effect after use")
    elif parsed.form == "pipeline":
        from kvz_stream import plan
        result["strategy"] = plan(lines) or "buffered"
    elif parsed.form == "model" and not re.match(
            r"(?:let|each|when|define|import|reveal|return|show|explain)\b|[a-zA-Z_]\w*\s*(?::|=\s*\[)", lines[0][1]):
        raise ValueError(f"Line {lines[0][0]}: unrecognised opening statement")
    return result


def expand_challenge(text):
    """Render the explicit removal-only program without executing it."""
    source = parse_source(text)
    c = source.claim
    if source.form != "question" or not c or c.strict is None:
        raise ValueError("--expand requires a question ending in a removal challenge")
    unit = "people" if c.identity else "records"
    key = f"    identify people by {c.identity}\n" if c.identity else ""
    rule = f"    retain at least {c.retained} {unit}\n" if c.retained else ""
    expanded = (
        f'use "{c.file}"\ngroup by {c.group}\n\n'
        f'claim {c.name} {{\n'
        f'    mean({c.field}["{c.left}"]) {c.op} mean({c.field}["{c.right}"])\n'
        f'}}\n\nchallenge {c.name} {{\n'
        f'    allow removal\n    budget {c.strict} {unit}\n{key}{rule}}}\n\n'
        'show first reversal\nreplay reversal\n'
    )
    if parse_source(expanded).claim != c:
        raise ValueError("Cannot expand these labels without changing the comparison")
    return expanded
