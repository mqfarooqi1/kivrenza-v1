"""Ordered CSV transformations with exact arithmetic and source row provenance."""
import ast
import sqlite3
from kvz_performance import stage
from kvz_index import Indexes
from contextlib import ExitStack
from kvz_stream import Stream, StreamError, plan
from collections import deque
import csv
import hashlib
import io
import json
from datetime import date
import keyword
import re
from fractions import Fraction
from pathlib import Path
from statistics import median

from kvz_language import ID, _check, _comparison, _expr, _unknown
from kvz_source import statements
import operator
import difflib


def _path(base, filename):
    path = base / filename
    if isinstance(base, Path) and path.resolve().parent != base.resolve():
        raise ValueError("CSV must be beside the program")
    return path


def _headers(reader):
    columns = next(reader, [])
    if not columns or len(set(columns)) != len(columns):
        raise ValueError("expected unique CSV headers")
    for name in columns:
        if not re.fullmatch(ID, name) or keyword.iskeyword(name):
            raise ValueError(f"invalid column name {name!r}")
    return columns


def _load(base, filename):
    path = _path(base, filename)
    raw = path.read_bytes()
    reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    columns = _headers(reader)
    rows = []
    for index, fields in enumerate(reader, 1):
        if index > 10000:
            raise ValueError("take supports at most 10000 rows")
        if len(fields) != len(columns):
            raise ValueError(f"row {index}: expected {len(columns)} fields")
        rows.append((dict(zip(columns, fields)), [index]))
    return columns, rows, hashlib.sha256(raw).hexdigest()


def _number(row, name, index):
    token = row[name]
    if isinstance(token, Fraction):
        return token
    if token.isascii() and token.isdigit():
        return Fraction(int(token))
    if not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)", token.strip()):
        if not token.strip():
            hint = f"blank cell. Use keep {name} is present or fill {name} with a number"
        elif re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", token.strip()):
            hint = "date-like text. Use days_between(start, end) for elapsed days"
        else:
            hint = "found text"
        raise ValueError(f"row {index}, column {name}: expected a decimal number, {hint}")
    return Fraction(token.strip())


def _compile(expr, columns):
    """Bind only validated arithmetic operations. Decimal literals stay exact."""
    _check(expr, columns, {})
    operations = {ast.Add: operator.add, ast.Sub: operator.sub,
                  ast.Mult: operator.mul, ast.Div: operator.truediv}

    def bind(node):
        if isinstance(node, ast.Name):
            return lambda row, index: _number(row, node.id, index)
        if isinstance(node, ast.Constant):
            constant = Fraction(ast.get_source_segment(expr.text, node))
            return lambda row, index: constant
        if isinstance(node, ast.UnaryOp):
            operand = bind(node.operand)
            return operand if isinstance(node.op, ast.UAdd) else lambda r, i: -operand(r, i)
        if isinstance(node, ast.BinOp):
            left, right = bind(node.left), bind(node.right)
            operation = operations[type(node.op)]
            return lambda r, i: operation(left(r, i), right(r, i))
        raise ValueError("expected a numeric expression")

    calculate = bind(expr.tree)

    def evaluate(row, index):
        try:
            return calculate(row, index)
        except ZeroDivisionError as exc:
            raise ValueError(f"row {index}: division requires a nonzero constant") from exc
    return evaluate


def _column(name, columns):
    if name not in columns:
        _unknown(name, columns)


def _missing(value):
    return isinstance(value, str) and not value.strip()


def _date(value, name, index):
    token = str(value).strip()
    if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", token):
        try:
            return date.fromisoformat(token)
        except ValueError:
            pass
    raise ValueError(f"row {index}, column {name}: expected a valid YYYY-MM-DD date")


def _derive(rhs, columns):
    pair = re.fullmatch(rf"days_between\(\s*({ID})\s*,\s*({ID})\s*\)", rhs)
    if pair:
        start, end = pair.groups()
        _column(start, columns)
        _column(end, columns)

        def elapsed(row, index):
            a = _date(row[start], start, index)
            b = _date(row[end], end, index)
            return Fraction((b - a).days)
        return elapsed
    functions = {"trim": str.strip, "upper": str.upper, "lower": str.lower}
    ops = []
    while call := re.fullmatch(r"(trim|upper|lower)\((.*)\)", rhs):
        ops.append(functions[call[1]])
        rhs = call[2].strip()
    if ops:
        _column(rhs, columns)

        def transform(row, index):
            result = str(row[rhs])
            for op in reversed(ops):
                result = op(result)
            return result
        return transform
    return _compile(_expr(rhs), columns)


def _predicate(condition, columns):
    check = re.fullmatch(rf"({ID})\s+is\s+(missing|present)", condition)
    if check:
        _column(check[1], columns)
        return lambda row, index: _missing(row[check[1]]) == (check[2] == "missing")
    compare = re.fullmatch(rf'({ID})\s*(==|!=)\s*(".*")', condition)
    if compare:
        _column(compare[1], columns)
        literal = json.loads(compare[3])
        return lambda row, index: (str(row[compare[1]]) == literal) == (compare[2] == "==")
    a, op, b = _comparison(condition)
    left, right = _compile(a, columns), _compile(b, columns)
    sign = 1 if op == ">" else -1
    return lambda row, index: sign * (left(row, index) - right(row, index)) > 0


def _summary(rows, key, measures):
    groups = {}
    for row, indices in rows:
        if not str(row[key]).strip():
            raise ValueError(f"row {indices[0]}: empty group {key}")
        groups.setdefault(row[key], []).append((row, indices))
    result = []
    for label, records in groups.items():
        output = {key: label}
        for alias, (op, column) in measures.items():
            values = [_number(r, column, ids[0]) for r, ids in records]
            output[alias] = {"sum": sum, "mean": lambda xs: sum(xs)/len(xs),
                             "min": min, "max": max, "median": median}[op](values)
        result.append((output, [i for _, ids in records for i in ids]))
    return result


def _connect(base, source, columns, rows, lookup, key):
    """Validate the full relationship before adding any fields."""
    _column(key, columns)
    fields, records, digest = _load(base, lookup)
    if key not in fields:
        raise ValueError(f"{lookup}: missing key column {key}")
    extra = [name for name in fields if name != key]
    overlap = set(extra).intersection(columns)
    if overlap:
        raise ValueError(f"rename overlapping column {min(overlap)} before connecting")
    index = {}
    for record, ids in records:
        token = record[key]
        if _missing(token):
            raise ValueError(f"{lookup} row {ids[0]}: blank {key}")
        if token in index:
            first = index[token][1]
            raise ValueError(f"{lookup}: duplicate {key} in rows {first} and {ids[0]}. "
                             "Expected one lookup row per key. No totals calculated.")
        index[token] = (record, ids[0])

    matches = {}
    missing = []
    for row, ids in rows:
        token = row[key]
        if _missing(token):
            raise ValueError(f"{source} row {ids[0]}: blank {key}")
        if token not in index:
            missing.append(ids[0])
        else:
            matches[ids[0]] = index[token][1]
    if missing:
        sample = ", ".join(map(str, missing[:10]))
        raise ValueError(f"{source}: {len(missing)} unmatched rows for {key} in {lookup}. "
                         f"Source rows (first 10): {sample}. No totals calculated.")
    for row, _ in rows:
        record = index[row[key]][0]
        row.update((name, record[name]) for name in extra)
    columns.extend(extra)
    unused = sorted(set(range(1, len(records)+1)) - set(matches.values()))
    audit = dict(source=lookup, sha256=digest, key=key, relationship="many to one",
                 matched=len(matches), lookup_count=len(records), unused=len(unused),
                 unused_rows=", ".join(map(str, unused)))
    return audit, matches


def _without(op, ordered, total, pos):
    """Aggregate after skipping one sorted entry, without copying the group."""
    size = len(ordered) - 1
    if not size:
        return None
    if op in ("sum", "mean"):
        remainder = total - ordered[pos][0]
        return remainder if op == "sum" else remainder / size

    def at(i):
        return ordered[i + (i >= pos)][0]

    if op == "min":
        return at(0)
    if op == "max":
        return at(size - 1)
    return (at((size-1)//2) + at(size//2)) / 2


def _ranking(rows, inputs, key, measures, name, direction, test):
    if name not in measures or len(rows) < 2:
        raise ValueError("rank a summary measure with at least two groups")
    op, column = measures[name]
    sign = 1 if direction == "descending" else -1
    scores = [sign * row[name] for row, _ in rows]
    gap = scores[0] - scores[1]
    labels = [str(row[key]) for row, _ in rows]
    report = dict(measure=name, operation=op, column=column, direction=direction,
                  first=labels[0], second=labels[1], gap=str(gap),
                  first_value=str(sign*scores[0]), second_value=str(sign*scores[1]),
                  first_count=len(rows[0][1]), second_count=len(rows[1][1]))
    if not test:
        return report
    if not gap:
        report["stability"] = dict(status="tied", tested=0)
        return report

    # A single change affects only one group. For a mean, larger groups
    # require a larger change in one observation for the same shift.
    if op in ("sum", "mean"):
        def tie_cost(i):
            size = len(rows[i][1]) if op == "mean" else 1
            return (scores[0] - scores[max(i, 1)]) * size
        choice = min(range(len(rows)), key=tie_cost)
        change = tie_cost(choice) * (-sign if choice == 0 else sign)
        report["single_change"] = dict(group=labels[choice], source_row=rows[choice][1][0],
                                       delta=str(change), column=column,
                                       opponent=labels[1 if choice == 0 else 0])

    values = {ids[0]: _number(r, column, ids[0]) for r, ids in inputs}
    counts = dict(retained=0, tied=0, overtaken=0, leader_removed=0, no_rival=0)
    worst = None
    critical = []
    for i, (_, ids) in enumerate(rows):
        ordered = sorted((values[j], j) for j in ids)
        total = sum(v for v, _ in ordered)
        for pos, (value, index) in enumerate(ordered):
            updated = _without(op, ordered, total, pos)
            if updated is None and i == 0:
                outcome = "leader_removed"
            elif updated is None and len(rows) == 2:
                outcome = "no_rival"
            else:
                leader = sign*updated if i == 0 else scores[0]
                # Best unaffected rival is the original second or third.
                candidates = [(scores[j], j) for j in (1, 2) if j < len(rows) and j != i]
                if i and updated is not None:
                    candidates.append((sign*updated, i))
                rival, j = max(candidates, key=lambda pair: pair[0])
                margin = leader - rival
                outcome = "retained" if margin > 0 else "tied" if margin == 0 else "overtaken"
                if worst is None or (margin, index) < worst[:2]:
                    worst = (margin, index, j, leader, rival, value)
            counts[outcome] += 1
            if outcome != "retained":
                critical.append(index)
    audit = dict(status="sensitive" if critical else "stable", tested=len(values),
                 counts=counts, affected_rows=", ".join(map(str, sorted(critical))))
    if worst:
        margin, index, j, leader, rival, value = worst
        audit["worst"] = dict(source_row=index, removed_value=str(value), margin=str(margin),
                              leader_value=str(sign*leader), rival=labels[j], rival_value=str(sign*rival))
    report["stability"] = audit
    return report


def analyse(program, base, *, stream=True):
    lines = deque(statements(program))
    with ExitStack() as resources:
        try:
            return _analyse(lines, base, resources, plan(lines) if stream else None)
        except sqlite3.Error as exc:
            raise ValueError(f"temporary uniqueness index failed: {exc}") from exc


def _analyse(lines, base, resources, mode):
    engine = None
    contract = None
    rows, columns, stages = [], [], {}
    filename = group = pending = connection = None
    summarized = ranked = revealed = False
    explanation = chart = simulation = None
    formulas = []
    expressions = []
    goal = investigation = forecast = learning = profile = None
    filled_after_derive = False
    while lines:
        n, line = lines.popleft()
        try:
            before = len(rows)
            if filename is None:
                take = re.fullmatch(r'take\s+"([A-Za-z0-9_][A-Za-z0-9_ .-]*\.csv)"', line)
                if not take:
                    raise ValueError('use take "file.csv"')
                filename = take[1]
                if mode:
                    engine = Stream(_path(base, filename), resources, mode, _headers)
                    columns = list(engine.columns)
                else:
                    columns, rows, digest = _load(base, filename)
            elif revealed:
                raise ValueError("reveal must be last")
            elif pending:
                if not re.fullmatch(r"expect\s+many\s+to\s+one", line):
                    raise ValueError("connect requires expect many to one on the next statement")
                connection, lookup_by_source = _connect(base, filename, columns, rows, *pending)
                pending = None
            elif re.fullmatch(r"expect\s*\{", line):
                if contract is not None or group is not None or len(stages) != (3 if connection else 1):
                    raise ValueError("use one expect block directly after take or a checked connect")
                from kvz_contract import validate
                if engine:
                    from kvz_contract import compile_contract
                    indexes, contract = Indexes(resources), {}
                    compiled = compile_contract(lines, columns, (), indexes)
                    if indexes:
                        with stage("indexing"):
                            original = engine.index_keys(indexes)
                        engine = Stream(_path(base, filename), resources, mode, _headers)
                        if list(engine.columns) != columns:
                            raise ValueError("CSV headers changed between validation passes")
                        engine.original = original
                    engine.contract = str(n), compiled, contract
                else:
                    rows, contract = validate(lines, columns, rows)
            elif chart is not None and line != "reveal":
                if line == "highlight unstable" and not chart["highlight"] and not chart["evidence"]:
                    if not ranked or name != chart["measure"]:
                        raise ValueError("rank the visualised measure before highlight unstable")
                    explanation = _ranking(rows, inputs, group_key, measures, name, direction, True)
                    chart["highlight"] = True
                elif line == "show evidence" and not chart["evidence"]:
                    chart["evidence"] = True
                else:
                    raise ValueError("after visualise use optional highlight unstable, show evidence and reveal in order")
            elif connect := re.fullmatch(rf'connect\s+"([A-Za-z0-9_][A-Za-z0-9_ .-]*\.csv)"\s+by\s+({ID})', line):
                if len(stages) != 1 or group is not None:
                    raise ValueError("use one connect directly after take")
                pending = connect.groups()
            elif group is not None:
                if line != "}":
                    measure = re.fullmatch(rf"({ID})\s*=\s*(sum|mean|min|max|median)\(({ID})\)", line)
                    if not measure:
                        raise ValueError("expected a measure such as total = sum(profit)")
                    alias, op, column = measure.groups()
                    if alias == group or alias in measures or keyword.iskeyword(alias):
                        raise ValueError(f"duplicate or invalid measure {alias}")
                    if column not in columns:
                        _unknown(column, columns)
                    measures[alias] = (op, column)
                    continue
                if not measures:
                    raise ValueError("provide at least one measure")
                inputs, group_key = rows, group
                if engine:
                    with stage("grouping"):
                        rows, before, digest = engine.reduce(group, measures, stages, _number, n)
                else:
                    rows = _summary(rows, group, measures)
                columns = [group, *measures]
                group = None
                summarized = True
                line = "summarise"
            elif line == "reveal totals" and not engine:
                raise ValueError("reveal totals requires a streaming summary with sum, mean, min or max")
            elif line in ("reveal", "reveal totals"):
                revealed = True
            elif visual := re.fullmatch(rf"visualise\s+({ID})\s+by\s+({ID})", line):
                if not summarized:
                    raise ValueError("summarise by a group before visualise")
                metric, label = visual.groups()
                if metric not in measures:
                    _unknown(metric, measures)
                if label != group_key:
                    raise ValueError(f"visualise {metric} by {group_key}")
                if ranked and name != metric:
                    raise ValueError(f"visualise the ranked measure {name} or change rank")
                chart = dict(measure=metric, group=label, highlight=False, evidence=False)
            elif ranked and line in ("explain ranking", "test stability"):
                if not summarized:
                    raise ValueError("summarise by a group before explaining a ranking")
                if explanation and (line == "explain ranking" or "stability" in explanation):
                    raise ValueError("use explain ranking once before test stability")
                explanation = _ranking(rows, inputs, group_key, measures, name, direction,
                                       line == "test stability")
            elif ranked:
                raise ValueError("use explain ranking, test stability or reveal after rank")
            elif rank := re.fullmatch(rf"rank\s+({ID})\s+(ascending|descending)", line):
                name, direction = rank.groups()
                if name not in columns:
                    _unknown(name, columns)
                rows.sort(key=lambda item: _number(item[0], name, item[1].first if engine else item[1][0]),
                          reverse=direction == "descending")
                ranked = True
            elif summarized:
                raise ValueError("use rank or reveal after summarise")
            elif re.fullmatch(r"understand\s+data\s*\{", line):
                from kvz_profile import analyse as profile_data
                profile = profile_data(lines, rows, columns)
                revealed = True
            elif learn := re.fullmatch(rf"learn\s+({ID})\s*\{{", line):
                from kvz_learn import analyse as train
                learning = train(lines, learn[1], rows, columns, expressions, _number)
                revealed = True
            elif series := re.fullmatch(rf"observe\s+({ID})\s+over\s+({ID})", line):
                from kvz_forecast import analyse as forecast_series
                forecast = forecast_series(lines, series.groups(), rows, columns, _number)
                revealed = True
            elif study := re.fullmatch(rf"investigate\s+({ID})\s+affects\s+({ID})", line):
                from kvz_investigate import investigate
                investigation = investigate(lines, study[1], study[2], columns, rows)
                revealed = True
            elif achieve := re.fullmatch(rf"achieve\s+({ID})\s*(>=|<=)\s*([+-]?[0-9]+(?:\.[0-9]+)?)\s*\{{", line):
                if filled_after_derive:
                    raise ValueError("move fill before the first derive for achieve")
                from kvz_goal import solve
                goal = solve(lines, achieve.groups(), rows, columns, formulas, expressions, _number)
                revealed = True
            elif re.fullmatch(r"simulate\s*\{", line):
                if filled_after_derive:
                    raise ValueError("move fill before the first derive for simulation")
                from kvz_simulate import simulate
                simulation = simulate(lines, rows, columns, formulas, _number)
                revealed = True
            elif keep := re.fullmatch(r"keep\s+(.+)", line):
                matches = _predicate(keep[1], columns)
                if engine:
                    engine.ops.append((str(n), None, matches))
                rows = [(r, ids) for r, ids in rows if matches(r, ids[0])]
            elif fill := re.fullmatch(rf'fill\s+({ID})\s+with\s+(".*"|[+-]?[0-9]+(?:\.[0-9]+)?)', line):
                if formulas:
                    filled_after_derive = True
                name, token = fill.groups()
                _column(name, columns)
                replacement = json.loads(token) if token.startswith('"') else Fraction(token)
                if _missing(replacement):
                    raise ValueError("provide a nonblank replacement")
                changed = []
                for row, ids in rows:
                    if _missing(row[name]):
                        row[name] = replacement
                        changed.append(str(ids[0]))
                stages[str(n)] = dict(step="fill", before=before, after=len(rows),
                                      column=name, filled=len(changed), source_rows=", ".join(changed))
                continue
            elif derive := re.fullmatch(rf"derive\s+({ID})\s*=\s*(.+)", line):
                name, rhs = derive.groups()
                if name in columns or keyword.iskeyword(name):
                    raise ValueError(f"duplicate or invalid column {name}")
                evaluate = _derive(rhs, columns)
                if engine:
                    engine.ops.append((str(n), name, evaluate))
                formulas.append((name, evaluate))
                expressions.append((name, rhs))
                for row, ids in rows:
                    row[name] = evaluate(row, ids[0])
                columns.append(name)
            elif block := re.fullmatch(rf"summarise\s+by\s+({ID})\s*\{{", line):
                group = block[1]
                if group not in columns:
                    _unknown(group, columns)
                measures = {}
                continue
            else:
                word = line.split()[0]
                match = difflib.get_close_matches(word, ("connect", "keep", "fill", "derive",
                    "summarise", "rank", "reveal", "visualise"), n=1, cutoff=0.7)
                if match and match[0] != word:
                    raise ValueError(f"unknown instruction {word}. Did you mean {match[0]}?")
                raise ValueError("expected keep, fill, derive, summarise by, rank or reveal")
            stages[str(n)] = dict(step=line.split()[0], before=before, after=len(rows))
        except StreamError:
            raise
        except (SyntaxError, ValueError, csv.Error, OSError, ArithmeticError, RecursionError) as exc:
            raise ValueError(f"line {n}: {exc}") from exc
    if pending:
        raise ValueError("connect requires expect many to one")
    if group is not None:
        raise ValueError("missing closing brace for summarise")
    if not revealed and chart is None:
        raise ValueError("end the pipeline with reveal")
    if profile is not None:
        table = dict(source=filename, stages=stages, columns=", ".join(columns), profile=profile)
        if contract is not None:
            table["contract"] = contract
        if connection:
            table["connection"] = connection
        return dict(csv_sha256=digest, pipeline=table)
    output = {str(i): dict(values={k: str(v) for k,v in row.items()},
                           **(ids.evidence() if engine else dict(source_rows=", ".join(map(str, ids)))))
              for i, (row, ids) in enumerate(rows, 1)}
    table = dict(source=filename, stages=stages, columns=", ".join(columns), rows=output)
    if mode == "counts" and not output:
        table["evidence"] = "counts"
    if learning is not None:
        table["learning"] = learning
    if forecast is not None:
        table["forecast"] = forecast
    if investigation is not None:
        table["investigation"] = investigation
    if goal is not None:
        table["goal"] = goal
    if simulation is not None:
        table["simulation"] = simulation
    if contract is not None:
        table["contract"] = contract
    if chart is not None:
        values = [row[chart["measure"]] for row, _ in rows]
        low = min([0, *values])
        high = max([0, *values])
        span = high - low or 1
        chart["zero"] = float(-low / span)
        chart["minimum"], chart["maximum"] = str(low), str(high)
        for i, value in enumerate(values, 1):
            output[str(i)]["bar"] = float(value / span)
        table["chart"] = chart
    if explanation:
        table["ranking"] = explanation
    if connection:
        table["connection"] = connection
        for i, (_, ids) in enumerate(rows, 1):
            output[str(i)]["lookup_rows"] = ", ".join(str(lookup_by_source[j]) for j in ids)
    return dict(csv_sha256=digest, pipeline=table)
