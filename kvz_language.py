"""Statement AST and compiler for Kivrenza numeric models and pure modules."""
from kvz_source import RANGE_DEF, classify, statements
import ast
import csv
import io
from fractions import Fraction
from dataclasses import dataclass
import difflib
import hashlib
import json
import keyword
import operator
from pathlib import Path
import re

from kvz_probability import Linear, expression, probability, describe

ID = r"[A-Za-z_]\w*"


@dataclass(frozen=True)
class Expr:
    text: str
    tree: ast.AST


@dataclass(frozen=True)
class Statement:
    line: int
    kind: str
    name: str
    args: tuple


@dataclass(frozen=True)
class Program:
    kind: str
    body: tuple


def _expr(text):
    text = text.strip()
    node = ast.parse(text, mode="eval").body
    for part in ast.walk(node):
        if not isinstance(part, (ast.BinOp, ast.UnaryOp, ast.Name, ast.Load, ast.Constant,
                                 ast.Add, ast.Sub, ast.Mult, ast.Div, ast.USub, ast.UAdd, ast.Call)):
            raise ValueError("expected arithmetic or a named Kivrenza function")
        if isinstance(part, ast.Call) and (not isinstance(part.func, ast.Name) or part.keywords):
            raise ValueError("use positional arguments to a named Kivrenza function")
        if isinstance(part, ast.Constant) and not re.fullmatch(
                r"[0-9]+(?:\.[0-9]+)?", ast.get_source_segment(text, part)):
            raise ValueError("expected a plain decimal number")
    return Expr(text, node)


def _comparison(text):
    pieces = re.split(r"([<>])", text)
    if len(pieces) != 3:
        raise ValueError("use one strict comparison (< or >)")
    a, op, b = pieces
    return _expr(a), op, _expr(b)


def parse(text):
    """Parse declarations and blocks. Never interpret Python statements."""
    lines = []
    opening = None
    for n, line in statements(text):
        if opening is not None:
            if not re.match(r"(require|return)\s+", line):
                raise ValueError(f"line {n}: [F101] expected return expression for definition on line {opening}")
            lines.append((n, line))
            if line.startswith("return"):
                lines.append((n, "}"))
                opening = None
            continue
        header = RANGE_DEF.fullmatch(line)
        if header:
            opening = n
            lines.append((n, f"define {header[1]}({header[2]}, {header[3]}) {{"))
            continue
        if re.fullmatch(r"}\s*otherwise\s*\{", line):
            lines.extend([(n, "}"), (n, "otherwise {")])
        else:
            lines.append((n, line))
    if opening is not None:
        raise ValueError(f"line {opening}: [F101] missing return expression")
    i = 0

    def block(mode, opening=1):
        nonlocal i
        statements = []
        while i < len(lines):
            n, line = lines[i]
            i += 1
            if line == "}":
                if mode == "top":
                    raise ValueError(f"line {n}: unexpected closing brace")
                if not statements:
                    raise ValueError(f"line {opening}: empty block")
                return tuple(statements)
            try:
                kind, name, args = statement(line, mode, n)
            except (SyntaxError, RecursionError, ValueError) as exc:
                if str(exc).startswith("line "):
                    raise
                raise ValueError(f"line {n}: {exc}") from exc
            if kind in ("origin", "dependencies", "expressions"):
                if not statements or statements[-1].kind != "display":
                    raise ValueError(f"line {n}: [F107] place this after show SERIES")
                shown = statements.pop()
                if kind in shown.args:
                    raise ValueError(f"line {n}: [F108] duplicate history request")
                statements.append(Statement(shown.line, "display", shown.name, (*shown.args, kind)))
                continue
            if kind == "explain":
                if not statements or statements[-1].kind not in ("show", "across", "transform"):
                    raise ValueError(f"line {n}: [F102] put explain result after show or a series transformation")
                prev = statements.pop()
                statements.append(Statement(prev.line, prev.kind, prev.name, (*prev.args, True)))
                continue
            statements.append(Statement(n, kind, name, args))
        if mode != "top":
            raise ValueError(f"line {opening}: missing closing brace")
        return tuple(statements)

    def statement(line, mode, n):
        if mode == "function":
            guard = re.fullmatch(rf"require\s+({ID})\s*(>=|<=|!=|==|>|<)\s*([+-]?[0-9]+(?:\.[0-9]+)?)", line)
            if guard:
                return "require", guard[1], (guard[2], Fraction(guard[3]))
            if line.startswith("require "):
                raise ValueError("use a parameter and a decimal limit, for example require count > 0")
            if not re.match(r"return\s+", line):
                raise ValueError("a function body contains one return expression")
            return "return", "", (_expr(line[7:]),)
        if re.match(r"reveal\s+", line):
            value = line[7:].strip()
            if value.startswith('"'):
                return "text", "", (json.loads(value),)
            return "reveal", "", (_expr(value),)
        if mode == "branch":
            raise ValueError("use reveal inside a conditional block")
        if mode == "top":
            if re.fullmatch(r"explain\s+origin", line):
                return "origin", "", ()
            if re.fullmatch(r"trace\s+dependencies", line):
                return "dependencies", "", ()
            if re.fullmatch(r"trace\s+expressions", line):
                return "expressions", "", ()
            transform = re.fullmatch(rf"({ID})\s*=\s*({ID})\s+across\s+({ID})", line)
            if transform:
                return "transform", transform[1], (transform[2], transform[3])
            selected = re.fullmatch(rf"show\s+({ID})\s+at\s+([+-]?[0-9]{{1,9}})", line)
            if selected:
                position = int(selected[2])
                if position < 1:
                    raise ValueError("[F109] series positions start at 1")
                return "display", selected[1], (position,)
            if re.match(rf"show\s+{ID}\s+at\b", line):
                raise ValueError("[F109] use show SERIES at POSITIVE_INTEGER")
            display = re.fullmatch(rf"show\s+({ID})", line)
            if display:
                return "display", display[1], ()
            series = re.fullmatch(rf"({ID})\s*=\s*\[(.*)\]", line)
            if series:
                parts = []
                depth = begin = 0
                for pos, char in enumerate(series[2]):
                    if char == "(":
                        depth += 1
                    elif char == ")":
                        depth -= 1
                    elif char == "," and depth == 0:
                        parts.append(series[2][begin:pos])
                        begin = pos + 1
                parts.append(series[2][begin:])
                if len(parts) < 2 or any(not x.strip() for x in parts):
                    raise ValueError("[F103] use at least two values, for example sales = [120, 180]")
                return "series", series[1], tuple(_expr(x) for x in parts)
            if re.fullmatch(r"explain\s+result", line):
                return "explain", "", ()
            if re.match(r"show\s+\w", line):
                across = re.fullmatch(rf"show\s+({ID})\s+across\s+({ID})", line)
                if across:
                    return "across", across[1], (across[2],)
                call = re.fullmatch(rf"show\s+({ID})\s+from\s+(.+?)\s+to\s+(.+)", line)
                if not call:
                    raise ValueError("[F104] try show growth from 120 to 180 or show growth across sales")
                return "show", call[1], (_expr(call[2]), _expr(call[3]))
            loop = re.fullmatch(r'each\s+"([A-Za-z0-9_][A-Za-z0-9_ .-]*\.csv)"\s*\{', line)
            if loop:
                return "each", loop[1], (block("row", n),)
        if mode == "row" and re.match(r"(?:each|define|import)\s", line):
            raise ValueError("put modules, functions and each blocks at the top level")
        m = re.fullmatch(r'import\s+"([A-Za-z_][A-Za-z_0-9-]*\.kvz)"', line)
        if m:
            return "import", m[1], ()
        m = re.fullmatch(rf"define\s+({ID})\s*\(([^()]*)\)\s*\{{", line)
        if m:
            params = tuple(s.strip() for s in m[2].split(",")) if m[2].strip() else ()
            if any(not re.fullmatch(ID, p) or keyword.iskeyword(p) for p in params) or len(set(params)) != len(params):
                raise ValueError("use unique parameter names")
            body = block("function", n)
            if body[-1].kind != "return" or any(g.kind != "require" for g in body[:-1]):
                raise ValueError("place requirements before one final return expression")
            for guard in body[:-1]:
                if guard.name not in params:
                    raise ValueError(f"line {guard.line}: {guard.name} is not a parameter of {m[1]}")
            return "define", m[1], (params, body[-1], body[:-1])
        m = re.fullmatch(r"when\s+(.+?)\s*\{", line)
        if m:
            nonlocal i
            condition = _comparison(m[1])
            yes = block("branch", n)
            no = ()
            if i < len(lines) and re.fullmatch(r"otherwise\s*\{", lines[i][1]):
                i += 1
                no = block("branch", lines[i-1][0])
            return "when", "", (condition, yes, no)
        m = re.fullmatch(rf"let\s+({ID})\s*=\s*(.+)", line)
        if m:
            return "estimate", m[1], (_expr(m[2]),)
        m = re.fullmatch(rf"({ID})\s*:\s*(uncertain|estimate|probability)\s*=\s*(.+)", line)
        if not m:
            raise ValueError('expected a declaration, define, import "file.kvz", when or reveal')
        name, kind, rhs = m.groups()
        if kind == "probability":
            return kind, name, _comparison(rhs)
        if kind == "uncertain":
            pair = re.split(r"\u00b1|\+/-", rhs)
            if len(pair) != 2:
                raise ValueError("expected mean +/- standard deviation")
            return kind, name, tuple(map(_expr, pair))
        return kind, name, (_expr(rhs),)

    return Program("model", block("top"))


def _unknown(name, choices):
    match = difflib.get_close_matches(name, choices, n=1)
    hint = f". Did you mean {match[0]}?" if match else ""
    raise ValueError(f"unknown name {name}{hint}")


def _check(expr, variables, functions):
    calls = {n.func for n in ast.walk(expr.tree) if isinstance(n, ast.Call)}
    for node in ast.walk(expr.tree):
        if isinstance(node, ast.Call):
            name = node.func.id
            if name not in functions:
                _unknown(name, functions)
            arity = len(functions[name][0])
            if len(node.args) != arity:
                raise ValueError(f"{name} expects {arity} arguments, received {len(node.args)}")
        elif isinstance(node, ast.Name) and node not in calls and node.id not in variables:
            _unknown(node.id, variables)


def _rows(raw):
    reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    headers = next(reader, [])
    if not headers or len(set(headers)) != len(headers):
        raise ValueError("expected a header with unique column names")
    for key in headers:
        if not re.fullmatch(ID, key) or keyword.iskeyword(key):
            raise ValueError(f"rename column {key!r} to a valid identifier")
    count = 0
    for count, fields in enumerate(reader, 1):
        if count > 10000:
            raise ValueError("each supports up to 10000 rows")
        if len(fields) != len(headers):
            raise ValueError(f"row {count}: expected {len(headers)} fields, got {len(fields)}")
        row = {}
        for key, field in zip(headers, fields):
            token = field.strip()
            if not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)", token):
                raise ValueError(f"row {count}, column {key}: expected a decimal number")
            row[key] = Linear(Fraction(token))
        yield count, row
    if not count:
        raise ValueError("expected at least one data row")


def analyse(text, base):
    program = parse(text)
    functions, env, results, modules, outputs, decisions = {}, {}, {}, {}, {}, {}
    steps = 0
    series = {}
    producers = {}
    history = {}
    scalar_producers = {}
    top_results = results

    def references(exprs):
        variables, called = set(), set()
        for expr in exprs:
            nodes = tuple(ast.walk(expr.tree))
            call_names = {node.func for node in nodes if isinstance(node, ast.Call)}
            called.update(node.id for node in call_names)
            variables.update(node.id for node in nodes if isinstance(node, ast.Name) and node not in call_names)
        return sorted(variables), sorted(called)

    def coefficients(value):
        return {name: str(term) for name, term in sorted(value.noise.items())}

    def expression_history(source, source_stmt, start, stop, output, output_position):
        # Discover the closure from syntax and values already evaluated. A
        # syntactic dependency can be present even if its coefficient cancels.
        inputs, needed_scalars, needed_functions = [], set(), set()
        for index in range(start, stop):
            expr, x = source_stmt.args[index], series[source][index]
            refs, calls = references((expr,))
            inputs.append(dict(position=index+1, expression=expr.text, dependencies=refs,
                               calls=calls, **describe(x, "estimate"), coefficients=coefficients(x)))
            needed_scalars.update(refs)
            needed_functions.update(calls)

        pending = list(needed_scalars)
        scalar_records = {}
        while pending:
            name = pending.pop()
            if name in scalar_records:
                continue
            stmt = scalar_producers[name]
            refs, calls = references(stmt.args)
            scalar_records[name] = dict(name=name, line=stmt.line, kind=stmt.kind,
                                        expressions=[e.text for e in stmt.args], dependencies=refs,
                                        calls=calls, result=dict(results[name]), coefficients=coefficients(env[name]))
            pending.extend(ref for ref in refs if ref not in scalar_records)
            needed_functions.update(calls)

        pending = list(needed_functions)
        function_records = {}
        while pending:
            name = pending.pop()
            if name in function_records:
                continue
            params, body, guards, origin = functions[name]
            _, calls = references(body.args)
            function_records[name] = dict(name=name, source=origin, return_line=body.line,
                                          parameters=list(params), expression=body.args[0].text, calls=calls,
                                          requires=[f"{g.name} {g.args[0]} {g.args[1]}" for g in guards])
            pending.extend(fn for fn in calls if fn not in function_records)

        positions = range(len(series[output])) if output_position is None else [output_position-1]
        return dict(method="syntactic-dependency-closure", source_series=source, source_line=source_stmt.line,
                    inputs=inputs, scalars=[scalar_records[name] for name in scalar_producers if name in scalar_records],
                    functions=[function_records[name] for name in functions if name in function_records],
                    output_coefficients=[dict(position=i+1, coefficients=coefficients(series[output][i]))
                                         for i in positions])

    def record_history(key, requests, position=None):
        # An adjacent-pair stage expands the contributing interval by one.
        # Keep one copy of each stage, even when output windows overlap.
        chain = []
        current = key
        while True:
            step = producers[current]
            chain.append((current, step))
            if step.kind == "series":
                break
            current = step.args[1]
        label = key if position is None else f"{key}[{position}]"
        info = history.setdefault(label, {})
        start = 0 if position is None else position - 1
        stop = len(series[current]) if position is None else start + len(chain)
        if "expressions" in requests:
            info["expressions"] = expression_history(current, step, start, stop, key, position)
        if "origin" in requests:
            info["origin"] = dict(series=current, line=step.line, width=len(chain),
                                  inputs=[dict(expression=e.text, **describe(x, "estimate"))
                                          for e,x in zip(step.args[start:stop], series[current][start:stop])])
            if position is not None:
                info["origin"].update(position=position, start=start+1, end=stop)
        if "dependencies" in requests:
            stages = []
            for output, st in reversed(chain):
                stage = dict(series=output, line=st.line, count=len(series[output]))
                if st.kind == "transform":
                    fn, parent = st.args[:2]
                    _, body, _, module = functions[fn]
                    stage.update(function=fn, source=module, formula=body.args[0].text,
                                 return_line=body.line, input=parent)
                stages.append(stage)
            info["dependencies"] = stages

    active, direct = [], set()
    comparisons = {">": operator.gt, "<": operator.lt, ">=": operator.ge,
                   "<=": operator.le, "==": operator.eq, "!=": operator.ne}

    def load_module(name):
        if name in active:
            raise ValueError("circular import: " + " -> ".join(active + [name]))
        if name in modules:
            return
        path = base / name
        if isinstance(base, Path) and path.resolve().parent != base.resolve():
            raise ValueError("module must be beside the program")
        active.append(name)
        try:
            raw = path.read_bytes()
            library = parse(raw.decode("utf-8-sig"))
            if not library.body:
                raise ValueError("empty module")
            dependencies = set()
            for item in library.body:
                try:
                    if item.kind == "define":
                        define(item, name)
                    elif item.kind == "import":
                        if item.name in dependencies:
                            raise ValueError(f"duplicate import {item.name}")
                        dependencies.add(item.name)
                        load_module(item.name)
                    else:
                        raise ValueError("modules may contain only imports and definitions")
                except (ValueError, OSError) as exc:
                    raise ValueError(f"line {item.line}: {exc}") from exc
            modules[name] = hashlib.sha256(raw).hexdigest()
        except (ValueError, OSError) as exc:
            raise ValueError(f"{name}: {exc}") from exc
        finally:
            active.pop()

    def define(stmt, origin="program"):
        params, body, guards = stmt.args
        if stmt.name in functions or stmt.name in results or stmt.name in series or keyword.iskeyword(stmt.name):
            raise ValueError(f"duplicate or invalid function {stmt.name}")
        try:
            _check(body.args[0], params, functions)
        except ValueError as exc:
            raise ValueError(f"{stmt.name}, return line {body.line}: {exc}") from exc
        functions[stmt.name] = (params, body, guards, origin)

    def call(name, args, trace=None, depth=0):
        nonlocal steps
        steps += 1
        if steps > 10000:
            raise ValueError("function call limit exceeded")
        params, body, guards, origin = functions[name]
        local = dict(zip(params, args))
        for guard in guards:
            op, limit = guard.args
            value = local[guard.name]
            where = f"{origin}, line {guard.line} in {name}"
            if value.noise:
                raise ValueError(f"{where}: {guard.name} requires a certain value")
            if not comparisons[op](value.center, limit):
                raise ValueError(f"{where}: require {guard.name} {op} {limit} failed")
        expr = body.args[0]
        try:
            if trace is None:
                return expression(expr.text, local, call, expr.tree)
            children = []

            def nested(fn, values):
                return call(fn, values, children, depth+1)

            result = expression(expr.text, local, nested, expr.tree)
            node = dict(function=name, source=origin, return_line=body.line,
                        formula=expr.text, inputs={k: describe(x, "estimate") for k,x in local.items()},
                        passed=[f"{g.name} {g.args[0]} {g.args[1]}" for g in guards])
            if children:
                node["calls"] = children
            if depth:
                node["result"] = describe(result, "estimate")
            trace.append(node)
            return result
        except (ValueError, ArithmeticError) as exc:
            raise ValueError(f"{origin}, line {body.line} in {name}: {exc}") from exc

    def value(expr, variables):
        _check(expr, variables, functions)
        return expression(expr.text, variables, call, expr.tree)

    def difference(terms, variables):
        left, op, right = terms
        return value(left, variables).plus(value(right, variables).scale(-1)).scale(1 if op == ">" else -1)

    def reveal(stmt, env, results, outputs):
        if stmt.kind == "text":
            entry = dict(type="text", value=stmt.args[0])
        else:
            e = stmt.args[0]
            if isinstance(e.tree, ast.Name) and e.tree.id in results:
                entry = dict(results[e.tree.id], label=e.text)
            else:
                entry = dict(describe(value(e, env), "estimate"), label=e.text)
        outputs[str(len(outputs))] = entry

    def lookup(key):
        if key not in series:
            _unknown(key, series)
        return series[key]

    def evaluate_pairs(stmt, env, outputs):
        saving = stmt.kind == "transform"
        name = stmt.args[0] if saving else stmt.name
        if name not in functions:
            _unknown(name, functions)
        params = functions[name][0]
        if len(params) != 2:
            raise ValueError(f"[F105] {name} expects {len(params)} arguments, this operation supplies two")
        if stmt.kind == "show":
            pairs = [tuple(value(e, env) for e in stmt.args[:2])]
        else:
            values = lookup(stmt.args[1] if saving else stmt.args[0])
            if len(values) < 2:
                raise ValueError("[F106] across needs at least two values")
            pairs = zip(values, values[1:])
        explain = stmt.args[-1] is True
        saved = []
        for index, pair in enumerate(pairs, 1):
            trace = [] if explain else None
            try:
                result = call(name, pair, trace)
            except ValueError as exc:
                raise ValueError(f"{name} pair {index}: {exc}") from exc
            if saving:
                saved.append(result)
                if not explain:
                    continue
            label = f"{name} from {pair[0].center} to {pair[1].center}"
            entry = dict(describe(result, "estimate"), label=label)
            if explain:
                entry["explanation"] = trace[0]
            outputs[str(len(outputs))] = entry
        if saving:
            series[stmt.name] = tuple(saved)

    tables = {}

    def run(statements, env, results, decisions, outputs):
        for stmt in statements:
            kind, name, args = stmt.kind, stmt.name, stmt.args
            try:
                if kind in ("series", "transform"):
                    if name in results or name in functions or name in series or keyword.iskeyword(name):
                        raise ValueError(f"duplicate or invalid series name {name}")
                    if kind == "series":
                        series[name] = tuple(value(e, env) for e in args)
                    else:
                        evaluate_pairs(stmt, env, outputs)
                    producers[name] = stmt
                elif kind == "display":
                    values = lookup(name)
                    position = args[0] if args and isinstance(args[0], int) else None
                    requests = args[1:] if position is not None else args
                    if position is not None and position > len(values):
                        raise ValueError(f"[F109] {name} has {len(values)} values; position {position} is out of range")
                    if requests:
                        record_history(name, requests, position)
                    selected = enumerate(values, 1) if position is None else [(position, values[position-1])]
                    for index, x in selected:
                        outputs[str(len(outputs))] = dict(describe(x, "estimate"), label=f"{name}[{index}]")
                elif kind in ("show", "across"):
                    evaluate_pairs(stmt, env, outputs)
                elif kind == "each":
                    path = base / name
                    if isinstance(base, Path) and path.resolve().parent != base.resolve():
                        raise ValueError("CSV must be beside the program")
                    raw = path.read_bytes()
                    rows = {}
                    for index, columns in _rows(raw):
                        conflict = columns.keys() & (results.keys() | functions.keys())
                        if conflict:
                            raise ValueError(f"column {min(conflict)} conflicts with an existing name")
                        inherited = results.copy()
                        bindings = {key: describe(x, "estimate") for key, x in columns.items()}
                        local = {**inherited, **bindings}
                        trace, shown = {}, {}
                        try:
                            run(args[0], {**env, **columns}, local, trace, shown)
                        except ValueError as exc:
                            raise ValueError(f"{name}, row {index}: {exc}") from exc
                        rows[str(index)] = dict(results={k:v for k,v in local.items() if k not in inherited},
                                                decisions=trace, outputs=shown)
                    counts = {}
                    for record in rows.values():
                        for line, decision in record["decisions"].items():
                            tally = counts.setdefault(line, dict(condition=decision["condition"], passed=0, failed=0))
                            tally["passed" if decision["passed"] else "failed"] += 1
                    tables[str(stmt.line)] = dict(source=name, sha256=hashlib.sha256(raw).hexdigest(),
                                                  rows=rows, counts=counts)
                elif kind == "import":
                    if name in direct:
                        raise ValueError(f"duplicate import {name}")
                    direct.add(name)
                    load_module(name)
                elif kind == "define":
                    define(stmt)
                elif kind in ("reveal", "text"):
                    reveal(stmt, env, results, outputs)
                elif kind == "when":
                    condition, yes, no = args
                    for child in yes + no:
                        if child.kind == "reveal":
                            e = child.args[0]
                            if not (isinstance(e.tree, ast.Name) and e.tree.id in results):
                                _check(e, env, functions)
                    a, op, b = condition
                    if isinstance(a.tree, ast.Name) and a.tree.id in results and results[a.tree.id]["type"] == "probability":
                        threshold = value(b, {})
                        if threshold.noise or not 0 <= threshold.center <= 1:
                            raise ValueError("probability threshold must be between 0 and 1")
                        p = results[a.tree.id]["value"]
                        margin = (p - float(threshold.center)) * (1 if op == ">" else -1)
                        accepted = margin > 0
                    else:
                        diff = difference(condition, env)
                        if diff.noise:
                            raise ValueError("uncertain condition: declare a probability and compare it to a threshold")
                        margin = str(diff.center)
                        accepted = diff.center > 0
                    decisions[str(stmt.line)] = dict(condition=f"{a.text} {op} {b.text}", passed=accepted, signed_margin=margin)
                    for child in yes if accepted else no:
                        reveal(child, env, results, outputs)
                else:
                    if name in results or name in functions or name in series:
                        raise ValueError(f"duplicate name {name}")
                    if kind == "probability":
                        results[name] = {"type":kind, "value": probability(difference(args, env))}
                        continue
                    if kind == "uncertain":
                        m, s = (value(e, {}) for e in args)
                        if s.center < 0:
                            raise ValueError("negative standard deviation")
                        x = Linear(m.center, {name:s.center} if s.center else {})
                    else:
                        x = value(args[0], env)
                    results[name] = describe(x, kind)
                    env[name] = x
                    if results is top_results:
                        scalar_producers[name] = stmt
            except (ValueError, csv.Error, OSError, OverflowError, RecursionError) as exc:
                raise ValueError(f"line {stmt.line}: {exc}") from exc

    run(program.body, env, results, decisions, outputs)
    if not program.body:
        raise ValueError("empty program")
    report = dict(model="linear Gaussian", results=results)
    if history:
        report["history"] = history
    if tables:
        report["tables"] = tables
    if functions:
        report["functions"] = {k: ", ".join(v[0]) for k,v in functions.items()}
    if modules:
        report["module_sha256"] = modules
    if decisions:
        report["decisions"] = decisions
    if outputs:
        report["outputs"] = outputs
    return report
