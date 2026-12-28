"""Input contracts. Evaluate every rule on the same original row set."""
from collections import Counter
from fractions import Fraction
from datetime import date
import operator
import re

from kvz_language import ID, _unknown

DECIMAL = r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)"
COMPARE = {">=": operator.ge, "<=": operator.le, ">": operator.gt,
           "<": operator.lt, "==": operator.eq, "!=": operator.ne}


ADVICE = {
    "missing": "Recover the missing value from the source or confirm that the field is optional.",
    "duplicate": "Compare all records with this identifier before merging or assigning a new ID.",
    "outside rule": "Check the original value and units against the stated limit.",
    "expected a decimal number": "Confirm the decimal separator and remove any unit after checking it.",
    "invalid money": "Confirm the currency and scale. Use 12.50 format without symbols or grouping. Do not silently round.",
    "invalid email": "Confirm the address with its owner. Check the local part and dotted domain.",
    "invalid date": "Confirm the calendar date and enter it as YYYY-MM-DD.",
    "invalid integer": "Check the original count. Use whole digits with an optional sign.",
}


def _email(value):
    local, _, domain = value.partition("@")
    parts = domain.split(".")
    label = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    return (len(value) <= 254 and 0 < len(local) <= 64
            and all(re.fullmatch(r"[A-Za-z0-9!#$%&'*+/=?^_~|{}-]+", x)
                    for x in local.split("."))
            and len(parts) >= 2 and all(re.fullmatch(label, x) for x in parts)
            and re.fullmatch("[A-Za-z]{2,63}", parts[-1]))


def _date(value):
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return False
    try:
        date.fromisoformat(value)
        return True
    except ValueError:
        return False


TYPES = {
    "money": lambda x: re.fullmatch(r"[+-]?[0-9]+(?:\.[0-9]{1,2})?", x),
    "integer": lambda x: re.fullmatch(r"[+-]?[0-9]+", x),
    "date": _date,
    "email": _email,
}


def _rule(text, columns, rows, indexes=None):
    field = re.fullmatch(rf"({ID})\s+(.+)", text)
    if not field:
        raise ValueError("expected a column and a rule")
    key, spec = field.groups()
    if key not in columns:
        _unknown(key, columns)
    spec = re.sub(r"^is\s+", "", spec)
    if spec in TYPES:
        return key, lambda token: None if TYPES[spec](token) else "invalid " + spec
    if spec == "present":
        return key, lambda token: None
    if spec == "unique":
        counts = (indexes[key] if indexes is not None
                  else Counter(row[key] for row, _ in rows))
        return key, lambda token: "duplicate" if counts[token] > 1 else None
    bounds = re.fullmatch(rf"between\s+({DECIMAL})\s+and\s+({DECIMAL})", spec)
    comparison = re.fullmatch(rf"(>=|<=|==|!=|>|<)\s*({DECIMAL})", spec)
    if bounds:
        lo, hi = map(Fraction, bounds.groups())
        if lo > hi:
            raise ValueError("lower bound exceeds upper bound")
        def valid(x):
            return lo <= x <= hi
    elif comparison:
        op, limit = COMPARE[comparison[1]], Fraction(comparison[2])
        def valid(x):
            return op(x, limit)
    else:
        raise ValueError("use is money, is date, is integer, is email, present, unique, between 0 and 120, or a numeric comparison")

    def numeric(token):
        if not re.fullmatch(DECIMAL, token.strip()):
            return "expected a decimal number"
        return None if valid(Fraction(token.strip())) else "outside rule"
    return key, numeric


def _block(lines, label):
    while lines:
        n, text = lines.popleft()
        if text == "}":
            return
        yield n, text
    raise ValueError(f"missing closing brace for {label}")


def compile_contract(lines, columns, rows, indexes=None):
    rules, checks = {}, []
    for n, text in _block(lines, "expect"):
        try:
            key, check = _rule(text, columns, rows, indexes)
        except ValueError as exc:
            raise ValueError(f"rule on line {n}: {exc}") from exc
        checks.append((str(n), key, check))
        rules[str(n)] = dict(rule=text, failed=0)
    if not rules:
        raise ValueError("expect needs at least one rule")

    actions = []
    if lines and re.fullmatch(r"on\s+(?:failure|violation)\s*\{", lines[0][1]):
        lines.popleft()
        for n, text in _block(lines, "on failure"):
            if text == "show impact" and indexes is not None and text not in actions:
                actions.append(text)
                continue
            if text not in ("explain", "quarantine", "suggest repair") or text in actions:
                raise ValueError(f"line {n}: use explain, suggest repair or quarantine once each")
            actions.append(text)
        if not actions:
            raise ValueError("on failure needs an action")
    return rules, checks, actions


def accepts(compiled, failures, row, index):
    rules, checks, _ = compiled
    passed = True
    for line, key, check in checks:
        token = row[key]
        reason = check(token) if token.strip() else "missing"
        if reason:
            passed = False
            rules[line]["failed"] += 1
            failures.setdefault(str(index), {})[line] = reason
    return passed


def finish(compiled, failures, checked):
    rules, _, actions = compiled
    suggest = "suggest repair" in actions
    if failures and "quarantine" not in actions:
        first = min(failures, key=int)
        line, reason = next(iter(failures[first].items()))
        raise ValueError(f"{len(failures)} rows failed validation. Row {first}: "
                         f"{rules[line]['rule']} ({reason}). Fix the input or explicitly quarantine."
                         + (" " + ADVICE[reason] if suggest else ""))
    audit = dict(checked=checked, accepted=checked-len(failures), quarantined=len(failures),
                 violations=sum(r["failed"] for r in rules.values()), rules=rules,
                 explain="explain" in actions or suggest, rejected=failures)
    if suggest:
        reasons = {reason for issues in failures.values() for reason in issues.values()}
        audit["suggestions"] = {reason: ADVICE[reason] for reason in sorted(reasons)}
    return audit


def validate(lines, columns, rows):
    compiled = compile_contract(lines, columns, rows)
    failures = {}
    kept = [(row, ids) for row, ids in rows if accepts(compiled, failures, row, ids[0])]
    return kept, finish(compiled, failures, len(rows))
