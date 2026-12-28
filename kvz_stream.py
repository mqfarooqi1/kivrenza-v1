"""One-pass CSV grouping for reducible Kivrenza pipelines."""
import csv
import sys
from kvz_performance import observe_batch
from kvz_batch import dispatch
from fractions import Fraction
import hashlib
import io
import re
from pathlib import Path

from kvz_language import ID
from kvz_contract import accepts, finish


def plan(lines):
    """Recognise the statement shape. The pipeline parser still validates names and expressions."""
    steps = iter(text for _, text in lines)
    if not re.match(r"take\s+", next(steps, "")):
        return None
    step = next(steps, "")
    if re.fullmatch(r"expect\s*\{", step):
        for step in steps:
            if step == "}":
                break
        step = next(steps, "")
        if re.fullmatch(r"on\s+(failure|violation)\s*\{", step):
            for step in steps:
                if step == "}":
                    break
            step = next(steps, "")
    while re.fullmatch(r"(keep|derive)\s+.+", step):
        step = next(steps, "")
    if not re.fullmatch(rf"summarise\s+by\s+{ID}\s*\{{", step):
        return None
    fields = 0
    for step in steps:
        if step == "}":
            break
        if not re.fullmatch(rf"{ID}\s*=\s*(sum|mean|min|max)\({ID}\)", step):
            return None
        fields += 1
    tail = list(steps)
    if tail and re.fullmatch(rf"rank\s+{ID}\s+(ascending|descending)", tail[0]):
        tail.pop(0)
    if fields and tail in (["reveal"], ["reveal totals"]):
        return "counts" if tail == ["reveal totals"] else "references"


class DigestReader(io.RawIOBase):
    def __init__(self, source):
        self.source = source
        self.digest = hashlib.sha256()

    def readable(self):
        return True

    def readinto(self, buffer):
        n = self.source.readinto(buffer)
        self.digest.update(memoryview(buffer)[:n])
        return n


# Longer literals use the existing exact parser, including its error messages.
_FIXED = re.compile(r"([+-]?[0-9]*)\.([0-9]{1,18})")
_FACTORS = tuple(10**n for n in range(19))


class State:
    def __init__(self, first, mode):
        self.first = first
        self.ids = io.StringIO() if mode == "references" else None
        self.count = 0
        self.values = {}
        self.factors = {}

    def add(self, index, row, reducers, number):
        if self.ids is not None:
            if self.count:
                self.ids.write(", ")
            self.ids.write(str(index))
        self.count += 1
        for column, ops in reducers.items():
            token = row[column]
            factor = self.factors.get(column, 1)
            if isinstance(token, str) and token.isascii() and (
                    token.isdigit() or (token.startswith(("+", "-")) and token[1:].isdigit())):
                value = int(token) * factor
            elif isinstance(token, str) and len(token) <= 64 and (parts := _FIXED.fullmatch(token)):
                # Align the entire group/column to the finest scale seen so far.
                incoming = _FACTORS[len(parts[2])]
                if incoming > factor:
                    for operation in ops:
                        prior = operation, column
                        if prior in self.values:
                            self.values[prior] *= incoming // factor
                    self.factors[column] = factor = incoming
                value = int(parts[1] + parts[2]) * (factor // incoming)
            else:
                value = number(row, column, index) * factor
            for op in ops:
                key = op, column
                if key not in self.values:
                    self.values[key] = value
                elif op == "sum":
                    self.values[key] += value
                elif op == "min":
                    self.values[key] = min(self.values[key], value)
                else:
                    self.values[key] = max(self.values[key], value)

    def merge_sum(self, column, total, factor):
        key = "sum", column
        old = self.factors.get(column, 1)
        scale = max(old, factor)
        self.values[key] = self.values.get(key, 0) * (scale // old) + total * (scale // factor)
        self.factors[column] = scale

    def result(self, op, column):
        divisor = self.factors.get(column, 1)
        if op == "mean":
            return Fraction(self.values["sum", column], divisor * self.count)
        return Fraction(self.values[op, column], divisor)

    def evidence(self):
        if self.ids is None:
            return dict(source_count=str(self.count))
        return dict(source_rows=self.ids.getvalue())


def cold_small(path):
    return ("numpy" not in sys.modules and isinstance(path, Path)
            and path.stat().st_size < 2 * 1024**2)


class Stream:
    def __init__(self, path, resources, mode, headers):
        self.path = path
        source = path.open("rb") if isinstance(path, Path) else io.BytesIO(path.read_bytes())
        raw = DigestReader(resources.enter_context(source))
        self.digest = raw.digest
        text = resources.enter_context(io.TextIOWrapper(io.BufferedReader(raw),
                                                       encoding="utf-8-sig", newline=""))
        self.reader = csv.reader(text, strict=True)
        self.columns = tuple(headers(self.reader))
        self.contract = None
        self.original = None
        self.ops = []
        self.mode = mode

    def index_keys(self, indexes):
        positions = [(self.columns.index(name), counts) for name, counts in indexes.items()]
        for index, fields in enumerate(self.reader, 1):
            if len(fields) != len(self.columns):
                raise ValueError(f"row {index}: expected {len(self.columns)} fields")
            for position, counts in positions:
                counts.add(fields[position])
        return self.digest.hexdigest()

    def reduce(self, key, measures, stages, number, closing):
        reducers = {}
        for op, column in measures.values():
            reducers.setdefault(column, set()).add("sum" if op == "mean" else op)
        groups = {}
        take = next(iter(stages))
        current = take
        failures, impact = {}, {}
        if self.contract:
            line, compiled, audit = self.contract
            validation = stages[line]
            show = "show impact" in compiled[2]
            if show and (self.ops or key not in self.columns):
                raise ValueError("show impact requires grouping directly after validation")
        records = enumerate(self.reader, 1)
        if (self.mode == "counts" and not self.ops and not self.contract
                and all(ops == {"sum"} for ops in reducers.values())
                and len(self.columns) <= 16):
            columns = tuple(reducers)

            def merge(label, first, count, totals):
                if label not in groups:
                    groups[label] = State(first, self.mode)
                state = groups[label]
                state.count += count
                for column, (total, factor) in zip(columns, totals):
                    state.merge_sum(column, total, factor)

            if len(columns) > 1 and cold_small(self.path):
                def direct():
                    for index, fields in enumerate(self.reader, 1):
                        yield index, fields
                    observe_batch("startup", stages[take]["after"], len(columns))
                records = direct()
            else:
                records = dispatch(self.reader, self.columns, key, columns, merge, stages[take])
        try:
            for index, fields in records:
                if len(fields) != len(self.columns):
                    raise ValueError(f"row {index}: expected {len(self.columns)} fields")
                stages[take]["after"] += 1
                row = dict(zip(self.columns, fields))
                if self.contract:
                    validation["before"] += 1
                    passed = accepts(compiled, failures, row, index)
                    if show:
                        label = row[key]
                        if label not in impact:
                            impact[label] = dict(group=label, accepted=0, rejected=0)
                        impact[label]["accepted" if passed else "rejected"] += 1
                    if not passed:
                        continue
                    validation["after"] += 1
                for current, name, evaluate in self.ops:
                    stage = stages[current]
                    stage["before"] += 1
                    if name is None:
                        if not evaluate(row, index):
                            break
                    else:
                        row[name] = evaluate(row, index)
                    stage["after"] += 1
                else:
                    current = closing
                    label = row[key]
                    if not str(label).strip():
                        raise ValueError(f"row {index}: empty group {key}")
                    if label not in groups:
                        groups[label] = State(index, self.mode)
                    groups[label].add(index, row, reducers, number)
                current = take
        except (ValueError, csv.Error, OSError, ArithmeticError, RecursionError) as exc:
            raise StreamError(f"line {current}: {exc}") from exc
        if self.original and self.digest.hexdigest() != self.original:
            raise StreamError("CSV changed between validation passes")
        if self.contract:
            try:
                audit.update(finish(compiled, failures, validation["before"]))
                if show:
                    audit["impact"] = {str(i): item for i, item in enumerate(impact.values(), 1)}
            except ValueError as exc:
                raise StreamError(f"line {line}: {exc}") from exc
        results = []
        for label, state in groups.items():
            output = {key: label}
            for alias, args in measures.items():
                output[alias] = state.result(*args)
            results.append((output, state))
        return results, sum(s.count for s in groups.values()), self.digest.hexdigest()


class StreamError(ValueError):
    pass
