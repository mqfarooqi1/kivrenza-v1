"""Shared, quote-aware source scanning and non-destructive formatting."""
import re

TOKEN = re.compile(r'"(?:\\.|[^"\\])*"|#.*|[{}]')


def scan(source):
    for n, raw in enumerate(source.splitlines(), 1):
        delta = 0
        code = raw
        for match in TOKEN.finditer(raw):
            token = match[0]
            if token.startswith("#"):
                code = raw[:match.start()]
                break
            delta += (token == "{") - (token == "}")
        yield n, raw.strip(), code.strip(), delta


def statements(source):
    for n, _, code, _ in scan(source):
        if code:
            yield n, code


def classify(source):
    head = next((line for _, line in statements(source)), "")
    for pattern, kind in ((r"take\s+", "pipeline"), (r"from\s+", "question"),
                          (r"world\s+\w", "worlds"), (r'use\s+"', "data")):
        if re.match(pattern, head):
            return kind
    return "model"


RANGE_DEF = re.compile(r"define\s+([A-Za-z_]\w*)\s+from\s+([A-Za-z_]\w*)\s+to\s+([A-Za-z_]\w*)")


def format_source(source):
    in_range = False
    depth = 0
    result = []
    for _, line, code, delta in scan(source):
        indent = max(0, depth - int(code.startswith("}"))) + int(in_range)
        if RANGE_DEF.fullmatch(code):
            in_range = True
        elif in_range and re.match(r"return\s", code):
            in_range = False
        depth = max(0, depth + delta)
        if depth > 128:
            raise ValueError("formatting supports up to 128 nested blocks")
        if line:
            if code:
                line = re.sub(r"^([a-zA-Z_]\w*)\s*:\s*(\w+)\s*=\s*", r"\1 : \2 = ", line)
            line = "    "*indent + line
        result.append(line)
    return "\n".join(result) + ("\n" if source.endswith(("\r", "\n")) else "")
