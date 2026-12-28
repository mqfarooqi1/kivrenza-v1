"""Independent, bounded verifier for Kivrenza series provenance (stdlib only).

This module deliberately does not import or execute the Kivrenza interpreter.
"""
import argparse
import ast
import hashlib
import json
import keyword
import operator
import re
from fractions import Fraction as F
from pathlib import Path

FORMAT = "kivrenza.series-provenance/1"
ID = r"[A-Za-z_][A-Za-z0-9_]*"
NUMBER = r"[0-9]+(?:\.[0-9]+)?"
MAX_SOURCE = 256_000
MAX_EVIDENCE = 4_000_000
MAX_STEPS = 200_000


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode("ascii")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def seal(payload):
    return canonical(dict(payload, evidence_sha256=digest(canonical(payload)))) + b"\n"


def need(condition, message):
    if not condition:
        raise ValueError(message)


def read_limited(path, limit):
    with Path(path).open("rb") as source:
        raw = source.read(limit + 1)
    need(len(raw) <= limit, "provenance file size limit exceeded")
    return raw


def linear(center, noise=None):
    noise = {k: v for k, v in (noise or {}).items() if v}
    need(len(noise) <= 256, "too many noise sources")
    for x in (center, *noise.values()):
        need(x.numerator.bit_length() <= 2048 and x.denominator.bit_length() <= 2048,
             "rational size limit exceeded")
    return center, noise


def exact(x):
    return {"mean": str(x[0]), "coefficients": {k: str(v) for k, v in sorted(x[1].items())}}


def combine(a, b, op):
    ac, an = a
    bc, bn = b
    if isinstance(op, (ast.Add, ast.Sub)):
        sign = 1 if isinstance(op, ast.Add) else -1
        return linear(ac + sign*bc, {k: an.get(k, 0) + sign*bn.get(k, 0)
                                    for k in an.keys() | bn.keys()})
    if isinstance(op, ast.Mult):
        need(not (an and bn), "nonlinear uncertainty")
        return linear(ac*bc, {k: v*(bc if an else ac) for k, v in (an or bn).items()})
    if isinstance(op, ast.Div):
        need(not bn and bc != 0, "division requires a nonzero certain denominator")
        return linear(ac/bc, {k: v/bc for k, v in an.items()})
    raise ValueError("unsupported provenance operator")


def split_items(text):
    depth = start = 0
    parts = []
    for i, c in enumerate(text):
        depth += (c == "(") - (c == ")")
        need(depth >= 0 and depth <= 40, "invalid expression nesting")
        if c == "," and not depth:
            parts.append(text[start:i].strip())
            start = i + 1
    need(not depth, "unbalanced expression")
    parts.append(text[start:].strip())
    need(2 <= len(parts) <= 2000 and all(parts), "invalid or oversized series")
    return parts


def expression(text):
    text = text.strip()
    need(0 < len(text) <= 4000, "expression size limit exceeded")
    try:
        root = ast.parse(text, mode="eval").body
    except (SyntaxError, RecursionError) as exc:
        raise ValueError("invalid provenance expression") from exc
    refs, calls = set(), set()

    def walk(node, depth=0):
        need(depth <= 40, "expression nesting limit exceeded")
        if isinstance(node, ast.Constant):
            token = ast.get_source_segment(text, node) or ""
            need(re.fullmatch(NUMBER, token) and len(token) <= 128, "unsupported numeric literal")
        elif isinstance(node, ast.Name):
            need(re.fullmatch(ID, node.id), "invalid identifier")
            refs.add(node.id)
        elif isinstance(node, ast.BinOp):
            need(isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)), "unsupported operator")
            walk(node.left, depth+1)
            walk(node.right, depth+1)
        elif isinstance(node, ast.UnaryOp):
            need(isinstance(node.op, (ast.UAdd, ast.USub)), "unsupported unary operator")
            walk(node.operand, depth+1)
        elif isinstance(node, ast.Call):
            need(isinstance(node.func, ast.Name) and not node.keywords, "unsupported function call")
            calls.add(node.func.id)
            for arg in node.args:
                walk(arg, depth+1)
        else:
            raise ValueError("unsupported provenance expression")
    walk(root)
    return text, root, sorted(refs), sorted(calls)


def statements(raw):
    for n, line in enumerate(raw.decode("utf-8-sig").splitlines(), 1):
        # The accepted grammar contains quoted strings only in safe import names.
        code = re.sub(r'("(?:\\.|[^"\\])*")|#.*', lambda m: m[1] or "", line).strip()
        if code:
            yield n, code


class Replay:
    def __init__(self, path=None, *, source=None, module_reader=None):
        need((path is None) != (source is None), "provide a path or exact program bytes")
        self.path = Path(path) if path is not None else None
        self.source = source
        self.module_reader = module_reader
        self.env, self.scalar, self.functions = {}, {}, {}
        self.series, self.producers, self.modules, self.claims = {}, {}, {}, {}
        self.active = []
        self.steps = 0
        self.source_bytes = 0
        self.claim_bytes = 0

    def tick(self):
        self.steps += 1
        need(self.steps <= MAX_STEPS, "provenance execution limit exceeded")

    def fresh(self, name):
        need(not keyword.iskeyword(name) and name not in self.env and
             name not in self.series and name not in self.functions, "duplicate or invalid name: " + name)

    def checked(self, text, names):
        e = expression(text)
        need(set(e[2]) <= set(names) and set(e[3]) <= self.functions.keys(),
             "unknown or forward name in expression")
        for node in ast.walk(e[1]):
            if isinstance(node, ast.Call):
                need(len(node.args) == len(self.functions[node.func.id][0]["parameters"]),
                     "function arity mismatch")
        return e

    def evaluate(self, e, env, depth=0):
        text, root, _, _ = e
        need(depth <= 40, "function depth limit exceeded")

        def calc(node):
            self.tick()
            if isinstance(node, ast.Constant):
                return linear(F(ast.get_source_segment(text, node)))
            if isinstance(node, ast.Name):
                return env[node.id]
            if isinstance(node, ast.BinOp):
                return combine(calc(node.left), calc(node.right), node.op)
            if isinstance(node, ast.UnaryOp):
                x = calc(node.operand)
                return x if isinstance(node.op, ast.UAdd) else linear(-x[0], {k: -v for k, v in x[1].items()})
            return self.call(node.func.id, [calc(a) for a in node.args], depth+1)
        return calc(root)

    def call(self, name, args, depth=0):
        need(name in self.functions, "unknown function: " + name)
        record, expr, guards = self.functions[name]
        params = record["parameters"]
        need(len(params) == len(args), "function arity mismatch")
        env = dict(zip(params, args))
        for param, op, limit in guards:
            v = env[param]
            need(not v[1] and op(v[0], limit), "guard failed: " + param)
        return self.evaluate(expr, env, depth)

    def load(self, name):
        need(name not in self.active and len(self.active) < 20, "circular or deep import")
        if name in self.modules:
            return
        if self.path is not None:
            path = self.path.parent / name
            need(path.resolve().parent == self.path.parent.resolve(), "module must be beside program")
            raw = read_limited(path, MAX_SOURCE)
        else:
            need(callable(self.module_reader), "provide original module bytes")
            raw = self.module_reader(name)
            need(isinstance(raw, bytes) and len(raw) <= MAX_SOURCE, "invalid or oversized module bytes")
        self.active.append(name)
        self.parse(raw, name)
        self.active.pop()
        self.modules[name] = digest(raw)

    def parse(self, raw, module="program"):
        self.source_bytes += len(raw)
        need(self.source_bytes <= MAX_SOURCE, "total source size limit exceeded")
        lines = list(statements(raw))
        need(bool(lines), "empty program or module")
        imports = set()
        i = 0
        while i < len(lines):
            self.tick()
            n, line = lines[i]
            i += 1
            if m := re.fullmatch(r'import\s+"([A-Za-z0-9_][A-Za-z0-9_ .-]*\.kvz)"', line):
                need(m[1] not in imports, "duplicate import")
                imports.add(m[1])
                self.load(m[1])
                continue
            m = re.fullmatch(rf"define\s+({ID})\s*\(([^()]*)\)\s*\{{", line)
            named = re.fullmatch(rf"define\s+({ID})\s+from\s+({ID})\s+to\s+({ID})", line)
            if m or named:
                name = (m or named)[1]
                params = [p.strip() for p in m[2].split(",")] if m and m[2].strip() else ([named[2], named[3]] if named else [])
                self.fresh(name)
                need(len(params) <= 32 and len(set(params)) == len(params) and
                     all(re.fullmatch(ID, p) and not keyword.iskeyword(p) for p in params), "invalid parameters")
                guards, requires = [], []
                while i < len(lines):
                    ln, body = lines[i]
                    g = re.fullmatch(rf"require\s+({ID})\s*(>=|<=|!=|==|>|<)\s*([+-]?[0-9]+(?:\.[0-9]+)?)", body)
                    if not g:
                        break
                    need(g[1] in params and len(g[3]) <= 128, "invalid guard")
                    limit = F(g[3])
                    ops = {">": operator.gt, "<": operator.lt, ">=": operator.ge, "<=": operator.le,
                           "==": operator.eq, "!=": operator.ne}
                    guards.append((g[1], ops[g[2]], limit))
                    requires.append(f"{g[1]} {g[2]} {limit}")
                    i += 1
                need(i < len(lines) and lines[i][1].startswith("return "), "expected function return")
                ln, body = lines[i]
                expr = self.checked(body[7:], params)
                i += 1
                if m:
                    need(i < len(lines) and lines[i][1] == "}", "expected closing brace")
                    i += 1
                record = dict(name=name, source=module, return_line=ln, parameters=params,
                              expression=expr[0], calls=expr[3], requires=requires)
                self.functions[name] = (record, expr, guards)
                continue
            need(module == "program", "modules may contain only imports and functions")
            if m := re.fullmatch(rf"({ID})\s*=\s*\[(.*)\]", line):
                name = m[1]
                self.fresh(name)
                exprs = [self.checked(t, self.env) for t in split_items(m[2])]
                self.series[name] = [self.evaluate(e, self.env) for e in exprs]
                self.producers[name] = (n, exprs, None)
            elif m := re.fullmatch(rf"({ID})\s*=\s*({ID})\s+across\s+({ID})", line):
                name, fn, parent = m.groups()
                self.fresh(name)
                need(parent in self.series and len(self.series[parent]) >= 2, "invalid transform input")
                values = self.series[parent]
                self.series[name] = [self.call(fn, [a, b]) for a, b in zip(values, values[1:])]
                self.producers[name] = (n, None, parent)
            elif m := re.fullmatch(rf"show\s+({ID})(?:\s+at\s+(\+?[0-9]{{1,9}}))?", line):
                name, pos = m[1], int(m[2]) if m[2] else None
                need(name in self.series and (pos is None or 1 <= pos <= len(self.series[name])), "invalid display")
                requests = set()
                while i < len(lines) and lines[i][1] in ("trace expressions", "trace dependencies", "explain origin"):
                    request = lines[i][1]
                    need(request not in requests, "duplicate trace request")
                    requests.add(request)
                    i += 1
                if "trace expressions" in requests:
                    self.claim(name, pos)
            else:
                m = re.fullmatch(rf"let\s+({ID})\s*=\s*(.+)", line)
                typed = re.fullmatch(rf"({ID})\s*:\s*(estimate|uncertain)\s*=\s*(.+)", line)
                need(m or typed, f"line {n}: unsupported provenance statement")
                name = (m or typed)[1]
                self.fresh(name)
                kind = "estimate" if m else typed[2]
                body = m[2] if m else typed[3]
                if kind == "uncertain":
                    parts = body.split("+/-")
                    need(len(parts) == 2, "expected mean +/- deviation")
                    es = [self.checked(x, ()) for x in parts]
                    center, sd = (self.evaluate(e, {}) for e in es)
                    need(not center[1] and not sd[1] and sd[0] >= 0, "invalid uncertain declaration")
                    x = linear(center[0], {name: sd[0]})
                else:
                    es = [self.checked(body, self.env)]
                    x = self.evaluate(es[0], self.env)
                self.env[name] = x
                self.scalar[name] = dict(name=name, line=n, kind=kind, expressions=[e[0] for e in es],
                                         dependencies=sorted({p for e in es for p in e[2]}),
                                         calls=sorted({p for e in es for p in e[3]}), **exact(x))

    def claim(self, name, pos):
        label = name if pos is None else f"{name}[{pos}]"
        source = name
        width = 1
        while self.producers[source][2] is not None:
            source = self.producers[source][2]
            width += 1
        ln, exprs, _ = self.producers[source]
        start = 0 if pos is None else pos-1
        end = len(exprs) if pos is None else start+width
        inputs, refs, calls = [], set(), set()
        for j in range(start, end):
            self.tick()
            e = exprs[j]
            refs.update(e[2])
            calls.update(e[3])
            inputs.append(dict(position=j+1, expression=e[0], dependencies=e[2], calls=e[3],
                               **exact(self.series[source][j])))
        pending = list(refs)
        while pending:
            item = self.scalar[pending.pop()]
            calls.update(item["calls"])
            for dep in item["dependencies"]:
                if dep not in refs:
                    refs.add(dep)
                    pending.append(dep)
        pending = list(calls)
        while pending:
            for fn in self.functions[pending.pop()][0]["calls"]:
                if fn not in calls:
                    calls.add(fn)
                    pending.append(fn)
        indices = range(len(self.series[name])) if pos is None else [pos-1]
        claim = dict(source_series=source, source_line=ln, inputs=inputs,
                                  scalars=[v for k, v in self.scalar.items() if k in refs],
                                  functions=[v[0] for k, v in self.functions.items() if k in calls],
                                  outputs=[dict(position=j+1, **exact(self.series[name][j])) for j in indices])
        size = len(canonical(claim))
        # Count repeated requests too, to bound work even when labels repeat.
        self.claim_bytes += size
        need(self.claim_bytes <= MAX_EVIDENCE, "provenance claim size limit exceeded")
        self.claims[label] = claim

    def payload(self):
        raw = read_limited(self.path, MAX_SOURCE) if self.path is not None else self.source
        need(isinstance(raw, bytes) and len(raw) <= MAX_SOURCE, "invalid or oversized source bytes")
        self.parse(raw)
        need(bool(self.claims), "at least one traced series display is required")
        return dict(format=FORMAT, program_sha256=digest(raw), module_sha256=self.modules, claims=self.claims)


def verify(blob, program, expected_program_sha256=None):
    """Check exact evidence, including every claim, against supplied source bytes."""
    need(len(blob) <= MAX_EVIDENCE, "evidence size limit exceeded")
    return _verify_payload(blob, Replay(program).payload(), expected_program_sha256)


def verify_bytes(blob, source, module_reader=None, expected_program_sha256=None):
    """Independent in-memory verification; read modules only through the supplied callback."""
    need(len(blob) <= MAX_EVIDENCE, "evidence size limit exceeded")
    return _verify_payload(blob, Replay(source=source, module_reader=module_reader).payload(),
                           expected_program_sha256)


def _verify_payload(blob, expected, expected_program_sha256=None):
    need(len(blob) <= MAX_EVIDENCE, "evidence size limit exceeded")
    if expected_program_sha256 is not None:
        need(expected["program_sha256"] == expected_program_sha256, "trusted program fingerprint mismatch")
    # Require the canonical envelope itself: rejects duplicate keys, added fields,
    # altered values, non-canonical numbers and resealed tampering.
    need(blob == seal(expected), "provenance mismatch: source, module or exact claim differs")
    return expected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--program", type=Path, required=True)
    parser.add_argument("--program-sha256", help="optional independently trusted source fingerprint")
    args = parser.parse_args()
    try:
        payload = verify(read_limited(args.evidence, MAX_EVIDENCE), args.program, args.program_sha256)
    except (ValueError, OSError, RecursionError) as exc:
        parser.error(str(exc))
    print(f"Verified {len(payload['claims'])} exact series provenance claim(s).")


if __name__ == "__main__":
    main()
