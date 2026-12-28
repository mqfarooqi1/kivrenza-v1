"""World inheritance and deterministic scenario comparisons."""
import re
from kvz_source import statements
from concurrent.futures import ProcessPoolExecutor
from fractions import Fraction

from kvz_probability import analyse

ID = r"[A-Za-z_]\w*"


def parse(source):
    worlds, parents, outputs = {}, {}, {}
    active = None
    for n, line in statements(source):
        def fail(reason):
            raise ValueError(f"line {n}: {reason}")
        if active is None:
            header = re.fullmatch(rf"world\s+({ID})(?:\s+extends\s+({ID}))?\s*\{{", line)
            if header and not outputs:
                name, parent = header.groups()
                if name in worlds:
                    fail("duplicate world")
                if worlds and parent not in worlds:
                    fail("extend an earlier world")
                if not worlds and parent:
                    fail("the baseline cannot have a parent")
                worlds[name] = worlds[parent].copy() if parent else {}
                parents[name] = parent
                active, seen = name, set()
            elif line == "compare {" and len(worlds) >= 2 and not outputs:
                active = ""
            else:
                fail("expected world header or compare block after two worlds")
        elif line == "}":
            if not (worlds[active] if active else outputs):
                fail("empty baseline or comparison")
            active = None
        elif active:
            item = re.fullmatch(rf"({ID})\s*:\s*(uncertain|estimate)\s*=\s*(.+)", line)
            if not item:
                fail("expected typed input")
            key, kind, rhs = item.groups()
            inputs = worlds[active]
            if key in seen:
                fail("duplicate input")
            if parents[active] and (key not in inputs or inputs[key][0] != kind):
                fail("override an existing input with its original type")
            seen.add(key)
            inputs[key] = (kind, f"{key}: {kind} = {rhs}")
        else:
            item = re.fullmatch(rf"({ID})\s*:\s*(estimate|probability)\s*=\s*(.+)", line)
            if not item:
                fail("expected estimate or probability")
            key = item[1]
            if key in outputs or key in next(iter(worlds.values())):
                fail("duplicate output or input name")
            outputs[key] = line
    if active is not None or not outputs:
        raise ValueError("expected closed worlds and a final compare block")
    return worlds, parents, outputs


def evaluate(job):
    name, inputs, outputs = job
    lines = [entry[1] for entry in inputs.values()] + list(outputs.values())
    try:
        results = analyse("\n".join(lines))["results"]
    except ValueError as error:
        raise ValueError(f"world {name}, expanded {error}") from error
    return {key: results[key] for key in outputs}


def compare(source, workers=None):
    worlds, parents, outputs = parse(source)
    jobs = [(name, inputs, outputs) for name, inputs in worlds.items()]
    if workers is not None and workers < 1:
        raise ValueError("workers must be positive")
    count = min(workers or 4, len(jobs), 61)
    if count == 1:
        rows = list(map(evaluate, jobs))
    else:
        with ProcessPoolExecutor(max_workers=count) as pool:
            rows = list(pool.map(evaluate, jobs))
    for row in rows:
        for key, item in row.items():
            base = rows[0][key]
            if item["type"] == "probability":
                item["delta_pp"] = 100 * (item["value"] - base["value"])
            else:
                item["delta_mean"] = str(Fraction(item["mean"]) - Fraction(base["mean"]))
    return dict(baseline=next(iter(worlds)), parents=parents,
                worlds=dict(zip(worlds, rows)))


def display(report):
    print("Changes relative to " + report["baseline"] + " | pp = percentage points")
    for name, row in report["worlds"].items():
        print(name)
        for key, item in row.items():
            if "delta_pp" in item:
                print(f"  {key}: {item['value']:.2%} ({item['delta_pp']:+.2f} pp)")
            else:
                print(f"  {key}: {item['mean']} +/- {item['sd']:.4g} "
                      f"(mean change {item['delta_mean']})")
