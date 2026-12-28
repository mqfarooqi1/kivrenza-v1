"""Linear Gaussian expressions. Each independent source has its own coefficient."""
import ast
import math
import re
from dataclasses import dataclass, field
from fractions import Fraction as F


@dataclass
class Linear:
    center: F
    noise: dict = field(default_factory=dict)

    def scale(self, factor):
        return Linear(self.center * factor,
                      {k: a*factor for k,a in self.noise.items() if a*factor})

    def plus(self, other):
        terms = self.noise.copy()
        for k, a in other.noise.items():
            terms[k] = terms.get(k, 0) + a
            if not terms[k]:
                del terms[k]
        return Linear(self.center + other.center, terms)

    def sd(self):
        return math.hypot(*self.noise.values())


def expression(text, env, call=None, tree=None):
    text = text.strip()

    def visit(node):
        if isinstance(node, ast.Call) and call is not None:
            return call(node.func.id, [visit(arg) for arg in node.args])
        if isinstance(node, ast.Name):
            if node.id not in env:
                raise ValueError(f"unknown variable {node.id}")
            return env[node.id]
        if isinstance(node, ast.Constant):
            token = ast.get_source_segment(text, node)
            if re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", token):
                return Linear(F(token))
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            return visit(node.operand).scale(-1 if isinstance(node.op, ast.USub) else 1)
        if isinstance(node, ast.BinOp):
            a, b = visit(node.left), visit(node.right)
            if isinstance(node.op, ast.Add):
                return a.plus(b)
            if isinstance(node.op, ast.Sub):
                return a.plus(b.scale(-1))
            if isinstance(node.op, ast.Mult):
                if a.noise and b.noise:
                    raise ValueError("cannot multiply two uncertain values")
                return a.scale(b.center) if a.noise else b.scale(a.center)
            if isinstance(node.op, ast.Div):
                if b.noise or not b.center:
                    raise ValueError("division requires a nonzero constant")
                return a.scale(1 / b.center)
        raise ValueError("expected linear arithmetic with plain decimal numbers")

    return visit(tree if tree is not None else ast.parse(text, mode="eval").body)


def probability(diff):
    if not diff.noise:
        return float(diff.center > 0)
    # Normalize before converting to floats to preserve tiny relative differences.
    scale = max(abs(diff.center), *map(abs, diff.noise.values()))
    scaled = diff.scale(1 / scale)
    sd = scaled.sd()
    if not sd:
        return float(diff.center > 0)
    return math.erfc(-float(scaled.center) / sd / math.sqrt(2)) / 2


def describe(x, kind):
    sd = x.sd()
    if not math.isfinite(sd) or (x.noise and not sd):
        raise ValueError("standard deviation outside numeric range")
    return {"type": kind, "mean": str(x.center), "sd": sd}


def analyse(source):
    from kvz_language import analyse as run_model
    from pathlib import Path
    return run_model(source, Path.cwd())
