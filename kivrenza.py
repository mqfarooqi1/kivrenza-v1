"""Kivrenza 1.0 - statistical breakpoints and linear Gaussian models."""
import argparse
from kvz_index import index_budget
from kvz_tables import run_table, run_cursor, table_rows
from collections import Counter
from kvz_rank import RankIndex
from kvz_budget import current_meter, charge
from kvz_performance import stage
from functools import lru_cache
from kvz_data import run_arrow, run_duckdb, run_parquet, run_postgres, parquet_rows
import csv
import hashlib
import io
import json
import math
import re
import sys
from fractions import Fraction
from pathlib import Path

from kvz_removal import lower
from kvz_frontend import GRAMMAR, parse_source, inspect_source


def number(value):
    if not re.fullmatch(r"[+-]?\d+(?:\.\d+)?", value):
        raise ValueError(f"Expected a plain decimal, got {value!r}")
    return Fraction(value)


def solve(total, count, reference, op, value, limit):
    # Positive margin means the strict comparison holds.
    sign = 1 if op == "<" else -1
    margin = sign * (reference * count - total)
    loss = sign * (value - reference)
    if margin <= 0:
        return {"status": "already false", "minimum": 0}
    if loss <= 0:
        return {"status": "never fails at this value", "minimum": None}
    k = math.ceil(Fraction(margin) / loss)
    if k > limit:
        return {"status": "holds within limit", "minimum": None}
    def mean(n):
        return Fraction(total + n * value, count + n)
    return {"status": "breakpoint found", "minimum": k,
            "previous_mean": str(mean(k-1)), "new_mean": str(mean(k)),
            "outcome": "tie" if mean(k) == reference else "reversal"}


def percentile(stat):
    if stat.startswith("p"):
        return int(stat[1:])
    return {"min": 0, "median": 50, "max": 100}[stat]


def quantile_curve(sample, q, value):
    """Compatibility wrapper for an exact virtual-insertion quantile curve."""
    return RankIndex.from_sample(sample).curve(q, value)


def first_failure(evaluate, baseline, op, limit):
    # The first insertion can split an interpolation interval and cause
    # a transient failure. Once value is in the sample, further copies
    # move the rank toward its block from either side. Sums are linear.
    meter = current_meter()
    if meter is not None:
        raw_evaluate = evaluate
        def evaluate(k):
            meter.charge("search_evaluations")
            return raw_evaluate(k)
    def holds(k):
        return evaluate(k) < baseline if op == "<" else evaluate(k) > baseline

    if not holds(0):
        return {"status": "already false", "minimum": 0}
    if limit and not holds(1):
        limit = 1
    elif holds(limit):
        return {"status": "holds within limit", "minimum": None}
    lo, hi = 0, limit
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if holds(mid):
            lo = mid
        else:
            hi = mid
    current = evaluate(hi)
    return {"status": "breakpoint found", "minimum": hi,
            "previous": str(evaluate(lo)), "current": str(current),
            "outcome": "tie" if current == baseline else "reversal"}


def run(path, workers=None):
    path = Path(path)
    source = path.read_bytes()
    return _execute(source, path.parent, workers)


def run_text(program, *, base_dir=".", workers=1):
    """Run trusted source text, resolving CSV paths against base_dir."""
    return _execute(program.encode("utf-8"), Path(base_dir), workers)


def run_rows(program, rows):
    """Read (group, value, *dimensions) rows without file access."""
    return _execute(program.encode("utf-8"), None, 1, iter(rows))


def _fingerprint(parts):
    charge("fingerprint_parts", len(parts))
    digest = hashlib.sha256(b"kivrenza-v1\n")
    for part in parts:
        data = json.dumps(part, default=str, separators=(",", ":"))
        digest.update(data.encode("ascii") + b"\n")
    return digest.hexdigest()


class _DigestReader(io.RawIOBase):
    def __init__(self, file, digest):
        self.file, self.digest = file, digest

    def readable(self):
        return True

    def readinto(self, buf):
        n = self.file.readinto(buf)
        self.digest.update(memoryview(buf)[:n])
        return n


def _csv_pairs(path, group, field, digest, dimensions):
    # The playground supplies in-memory files, never filesystem paths.
    stream = path.open("rb") if isinstance(path, Path) else io.BytesIO(path.read_bytes())
    with stream:
        reader = io.BufferedReader(_DigestReader(stream, digest))
        with io.TextIOWrapper(reader, encoding="utf-8-sig", newline="") as text:
            yield from _records(text, group, field, dimensions)


def _records(text, group, field, dimensions):
    rows = csv.DictReader(text, strict=True)
    header = rows.fieldnames or []
    if len(set(header)) != len(header) or not {group, field, *dimensions} <= set(header):
        raise ValueError(f"Expected unique headers including {group}, {field} and {dimensions}")
    for row in rows:
        if None in row or None in row.values():
            raise ValueError(f"Malformed CSV at line {rows.line_num}")
        yield rows.line_num, row[group], row[field], tuple(row[d] for d in dimensions)


def _input_pairs(rows, dimensions):
    for i, row in enumerate(rows, 1):
        if isinstance(row, (str, bytes, dict)):
            raise ValueError(f"Expected a pair at row {i}")
        try:
            key, cell, *labels = row
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Expected a pair at row {i}") from exc
        if len(labels) != len(dimensions) or None in labels:
            raise ValueError(f"Expected {2+len(dimensions)} non-null columns at row {i}")
        if key is None or cell is None:
            raise ValueError(f"NULL group or value at row {i}")
        yield i, str(key), str(cell), tuple(map(str, labels))


def _execute(source, base, workers, pairs=None):
    if workers is not None and workers < 1:
        raise ValueError("workers must be positive")
    program = source.decode("utf-8-sig")
    parsed = parse_source(program)
    form, question, match = parsed.form, parsed.question, parsed.claim
    if parsed.paired:
        from kvz_paired import analyse
        p = lower(parsed)
        digest = None
        if pairs is None:
            digest = hashlib.sha256()
            pairs = _csv_pairs(base / p.file, p.period, p.field, digest, (p.identity,))
        else:
            pairs = _input_pairs(pairs, (p.identity,))
        try:
            result = analyse(p, pairs, number)
        finally:
            pairs.close()
        return dict(result, csv_sha256=digest.hexdigest() if digest else None,
                    program_sha256=hashlib.sha256(source).hexdigest())
    if pairs is not None and not question and not match:
        raise ValueError("Expected a CSV claim for row input")
    if form == "pipeline":
        from kvz_pipeline import analyse
        return dict(analyse(program, base), program_sha256=hashlib.sha256(source).hexdigest())
    if form == "worlds":
        from kvz_worlds import compare
        return dict(compare(program, workers), program_sha256=hashlib.sha256(source).hexdigest())
    if form == "model":
        from kvz_language import analyse
        return dict(analyse(program, base), program_sha256=hashlib.sha256(source).hexdigest())
    from kvz_effect import analyse as standardize
    effect = parsed.effect
    if effect:
        return dict(standardize(effect, base), program_sha256=hashlib.sha256(source).hexdigest())
    if not question and not match:
        raise ValueError("Invalid program. See demo.kvz. Both sides must use the same statistic, "
                         "the same column. Repeat the claim name in breakpoint or challenge.")
    strict = None
    if question:
        file, group, field, stats, left, op, right, trial, dimensions, minimum, exploring = question
        limit, value = trial or ("0", "0")
        budget = None
    elif match.strict is not None:
        plan = lower(parsed)
        file, group, field = plan.file, plan.period, plan.field
        left, op, right = plan.end, plan.operator, plan.start
        name, stat, identity = plan.name, "mean", plan.identity
        budget = strict = plan.limit
        dimensions, exploring = plan.columns[2:], False
        ids = {}
    else:
        dimensions, exploring = (), False
        file, group, name, stat, field, left, op, right = match[:8]
        limit, value, low, high, error, budget = match[8:14]
    if budget is not None and stat != "mean":
        raise ValueError("challenge requires two means")
    if left == right or group == field:
        raise ValueError("Use distinct groups and distinct columns")
    digest = None
    if pairs is None and isinstance(base, Path) and file.lower().endswith(".parquet"):
        pairs = parquet_rows(base / file, group, field, dimensions=dimensions)
    if pairs is None:
        digest = hashlib.sha256()
        pairs = _csv_pairs(base / file, group, field, digest, dimensions)
    else:
        pairs = _input_pairs(pairs, dimensions)
    partitions = {d: {} for d in dimensions} if exploring else {}
    frequencies = {left: Counter(), right: Counter()}
    # Cache repeated decimal strings within a single computation only.
    parse = lru_cache(maxsize=4096)(number)
    try:
        records = []
        meter = current_meter()
        for ordinal, (index, key, cell, labels) in enumerate(pairs, 1):
            if meter is not None:
                meter.charge("observations")
            if not key.strip():
                raise ValueError(f"Blank group at row {index}")
            if key in frequencies:
                try:
                    x = parse(cell.strip())
                    frequencies[key][x] += 1
                    if strict is not None and key == left:
                        records.append((ordinal, x))
                    if match and match.identity:
                        label = labels[0]
                        if not label or label != label.strip():
                            raise ValueError("Blank or padded person ID")
                        if key == left:
                            ids[ordinal] = label
                    elif dimensions:
                        if meter is not None:
                            meter.charge("partition_updates", len(dimensions) if exploring else 1)
                        if any(not label.strip() for label in labels):
                            raise ValueError("Missing subgroup label")
                        if exploring:
                            for dimension, label in zip(dimensions, labels):
                                bucket = partitions[dimension]
                                if (label,) not in bucket:
                                    bucket[(label,)] = {left: Counter(), right: Counter()}
                                bucket[(label,)][key][x] += 1
                        else:
                            if labels not in partitions:
                                partitions[labels] = {left: Counter(), right: Counter()}
                            partitions[labels][key][x] += 1
                except ValueError as error:
                    raise ValueError(f"Line {index}: {error}") from error
    finally:
        pairs.close()
        parse.cache_clear()
    raw_hash = digest.hexdigest() if digest else None
    charge("distribution_entries", sum(map(len, frequencies.values())))
    counts = {k: sum(freq.values()) for k, freq in frequencies.items()}
    totals = {k: sum((x*n for x,n in freq.items()), Fraction(0))
              for k, freq in frequencies.items()}
    if not all(counts.values()):
        raise ValueError(f"Both groups need observations: {counts}")
    means = {k: totals[k] / counts[k] for k in counts}
    # Reuse the sorted order already needed for stable group fingerprints.
    # Mean/sum and reversal workloads never allocate rank indexes.
    measures = stats if question else (stat,)
    needs_rank = budget is None and any(m not in ("mean", "sum") for m in measures)
    indexes = {}
    metrics = {}
    if needs_rank:
        with stage("frequency_index"):
            for label, freq in frequencies.items():
                ordered = sorted(freq.items())
                metrics[label] = _fingerprint(ordered)
                indexes[label] = RankIndex(ordered)
            del ordered
    else:
        metrics = {label: _fingerprint(sorted(freq.items())) for label, freq in frequencies.items()}
    if budget is not None:
        from kvz_challenge import challenge, replay
        if strict is not None:
            from kvz_challenge import reversal
            floor = plan.floor if plan.explicit_floor else None
            if identity:
                from kvz_challenge import people_reversal
                result = people_reversal(records, ids, means[right], op, int(strict), floor)
                result["identity"] = identity
            else:
                result = reversal(records, means[right], op, int(strict), floor)
            contract = _fingerprint(["reversal-v1", group, field, left, op, right,
                                     int(strict), _fingerprint(records)])
            if identity:
                contract = _fingerprint(["people-v3", contract, identity, list(ids.items())])
            if plan.explicit_floor:
                contract = _fingerprint(["retained-v2", contract, floor])
        else:
            options = (int(budget), number(low), number(high), number(error))
            result = challenge(frequencies[left], means[right], op, *options)
            observed = replay(frequencies[left], result["edits"])
            if observed != Fraction(result["current"]):
                raise ArithmeticError("Challenge replay disagrees with the search")
            contract = _fingerprint(["challenge-v1", group, field, left, op, right, *options])
        values = {label: str(x) for label, x in means.items()}
        return dict(contract_sha256=contract, group_sha256=metrics,
                    evidence_sha256=_fingerprint([contract, metrics[left], metrics[right]]),
                    statistic=stat, values=values, means=values, counts=counts,
                    claim=name, field=field, target=left, reference=right,
                    operator=op, limit=int(budget), csv_sha256=raw_hash,
                    program_sha256=hashlib.sha256(source).hexdigest(), **result)
    if question:
        v, bound = number(value), int(limit)

        def evaluate(frequencies, counts, metrics, *, prepared=None):
            if prepared is None:
                charge("distribution_entries", sum(map(len, frequencies.values())))
                local_totals = {k: sum(x*n for x,n in freq.items()) for k,freq in frequencies.items()}
                local_means = {k: local_totals[k] / counts[k] for k in counts}
                if needs_rank:
                    with stage("frequency_index"):
                        local_indexes = {k: RankIndex.from_sample(freq) for k,freq in frequencies.items()}
                else:
                    local_indexes = {}
            else:
                local_totals, local_means, local_indexes = prepared
            answers = {}
            for measure in stats:
                values, result = _evaluate_stat(measure, local_totals, counts, local_means,
                                                left, right, op, v, bound, local_indexes)
                holds = values[left] < values[right] if op == "<" else values[left] > values[right]
                item = dict(holds=holds, values={k:str(x) for k,x in values.items()})
                if trial:
                    contract = _fingerprint([group, field, measure, left, op, right, bound, str(v)])
                    item.update(result, evidence_sha256=_fingerprint([contract, metrics[left], metrics[right]]))
                answers[measure] = item
            return answers

        report = dict(answers=evaluate(frequencies, counts, metrics, prepared=(totals, means, indexes)), group=group, field=field, target=left, reference=right,
                    operator=op, counts=counts, group_sha256=metrics, csv_sha256=raw_hash,
                    trial=dict(limit=int(limit), value=value) if trial else None,
                    program_sha256=hashlib.sha256(source).hexdigest())

        report["disagreement"] = len({item["holds"] for item in report["answers"].values()}) > 1
        if exploring:
            from kvz_explore import explore
            report["explore"] = explore(report, partitions, minimum, evaluate, _fingerprint, frequencies)
        elif dimensions:
            from kvz_within import audit
            report["within"] = audit(report, partitions, dimensions, minimum, evaluate, _fingerprint)
        return report

    v, bound = number(value), int(limit)
    values, result = _evaluate_stat(stat, totals, counts, means,
                                    left, right, op, v, bound, indexes)
    contract = _fingerprint([group, field, stat, left, op, right, bound, str(v)])
    return dict(contract_sha256=contract, group_sha256=metrics,
                evidence_sha256=_fingerprint([contract, metrics[left], metrics[right]]),
                statistic=stat, values={k:str(x) for k,x in values.items()},
                claim=name, field=field, target=left, reference=right,
                operator=op, counts=counts, means={k:str(m) for k,m in means.items()},
                added_value=value, limit=int(limit),
                program_sha256=hashlib.sha256(source).hexdigest(),
                csv_sha256=raw_hash,
                **result)


def _evaluate_stat(stat, totals, counts, means, left, right, op, v, bound, indexes):
    charge("measures")
    if stat == "mean":
        result = solve(totals[left], counts[left], means[right], op, v, bound)
        values = means
        if result["minimum"]:
            result.update(previous=result["previous_mean"], current=result["new_mean"])
    else:
        if stat == "sum":
            def evaluate(k):
                return totals[left] + k * v
            baseline = totals[right]
        else:
            q = percentile(stat)
            evaluate = indexes[left].curve(q, v)
            baseline = indexes[right].curve(q, v)(0)
        values = {left: evaluate(0), right: baseline}
        result = first_failure(evaluate, baseline, op, bound)
    return values, result


def compare_claims(first, second):
    """Distinguish changes to the question, observations, and answer."""
    keys = ("minimum", "outcome", "status", "previous", "current", "values")
    labels = set(first["group_sha256"]) | set(second["group_sha256"])
    return {
        "same_contract": first["contract_sha256"] == second["contract_sha256"],
        "changed_groups": sorted(k for k in labels if
                                 first["group_sha256"].get(k) != second["group_sha256"].get(k)),
        "same_answer": all(first.get(k) == second.get(k) for k in keys),
    }


def register_sqlite(connection, program):
    """Bind one trusted program, with the grouping dimensions after the measure."""
    from kvz_data import columns
    arity = len(columns(program))

    class Claim:
        def __init__(self):
            self.rows = []

        def step(self, *values):
            self.rows.append(values)

        def finalize(self):
            return json.dumps(run_rows(program, self.rows), allow_nan=False)

    connection.create_aggregate("kivrenza_claim", arity, Claim)


def _fields(report, path=""):
    for key, value in report.items():
        pointer = path + "/" + key.replace("~", "~0").replace("/", "~1")
        if isinstance(value, dict):
            yield from _fields(value, pointer)
        else:
            yield pointer, value


def export_evidence(path, include_csv=False):
    """Issue a data-only package for a strict or paired CSV comparison."""
    path = Path(path)
    return _export_removal(path.read_bytes(), path.parent, include_csv)


def _export_removal(source, base, include_csv=False):
    import base64
    from kivrenza_verify import PEOPLE_FORMAT, FORMAT, RETAINED_FORMAT, canonical, verify
    parsed = parse_source(source.decode("utf-8-sig"))
    match = parsed.paired or parsed.claim
    if not parsed.paired and (not match or match.strict is None or not match.file.lower().endswith(".csv")):
        raise ValueError("Evidence export requires a removal-only CSV reversal")
    csv_path = base / match.file
    if isinstance(base, Path) and csv_path.resolve().parent != base.resolve():
        raise ValueError("Use a CSV beside the program")
    report = _execute(source, base, 1)
    raw = csv_path.read_bytes()
    if parsed.paired:
        from kivrenza_verify import PAIRED_FORMAT
        plan = lower(parsed)
        spec = {k: getattr(plan, k) for k in (
            "period", "field", "identity", "start", "end", "better", "limit", "floor")}
        result = {k: report[k] for k in (
            "matched", "start_only", "end_only", "improved", "unchanged", "worsened",
            "mean_change", "conclusion", "minimum", "first_tie", "remaining_target", "current")}
        result["removed"] = [e["pair_number"] for e in report["edits"].values()]
        payload = dict(format=PAIRED_FORMAT, csv_sha256=report["csv_sha256"],
                       comparison=spec, result=result)
    else:
        spec = {key: report[key] for key in ("field", "target", "reference", "operator", "limit")}
        spec["group"] = match.group
        a, b = spec["target"], spec["reference"]
        result = dict(before=report["means"][a], reference=report["means"][b],
                      after=report["current"], target_count=report["counts"][a],
                      reference_count=report["counts"][b], minimum=report["minimum"],
                      first_tie=report["first_tie"],
                      removed=[edit["record"] for edit in report["edits"].values()])
        if match.identity:
            spec["identity"] = match.identity
            for key in ("target_people", "remaining_target", "remaining_records"):
                result[key] = report[key]
        if match.retained:
            spec["minimum_retained"] = report["minimum_retained"]
            result["remaining_target"] = report["remaining_target"]
        payload = dict(format=PEOPLE_FORMAT if match.identity else RETAINED_FORMAT if match.retained else FORMAT, csv_sha256=report["csv_sha256"],
                       comparison=spec, result=result)
    if include_csv:
        payload["csv_base64"] = base64.b64encode(raw).decode("ascii")
    blob = canonical(dict(payload=payload, sha256=hashlib.sha256(canonical(payload)).hexdigest()))
    verify(blob, raw)
    return blob


def export_provenance(path):
    """Export the interpreter's exact expression trace, checked by independent replay."""
    from kivrenza_provenance_verify import Replay, verify
    # Fail closed on unsupported programs before executing the interpreter.
    Replay(path).payload()
    blob = _project_provenance(run(path, workers=1))
    verify(blob, path)
    return blob


def _project_provenance(report):
    from kivrenza_provenance_verify import FORMAT, seal, MAX_EVIDENCE
    outputs = {item["label"]: item for item in report["outputs"].values()}
    claims = {}
    for label, history in report.get("history", {}).items():
        if "expressions" not in history:
            continue
        trace = history["expressions"]
        name = label.split("[", 1)[0]
        inputs = [{k: item[k] for k in ("position", "expression", "dependencies", "calls", "mean", "coefficients")}
                  for item in trace["inputs"]]
        scalars = [dict({k: item[k] for k in ("name", "line", "kind", "expressions", "dependencies", "calls", "coefficients")},
                        mean=item["result"]["mean"]) for item in trace["scalars"]]
        values = [dict(item, mean=outputs[f"{name}[{item['position']}]"]["mean"])
                  for item in trace["output_coefficients"]]
        claims[label] = dict(source_series=trace["source_series"], source_line=trace["source_line"],
                             inputs=inputs, scalars=scalars, functions=trace["functions"], outputs=values)
    payload = dict(format=FORMAT, program_sha256=report["program_sha256"],
                   module_sha256=report.get("module_sha256", {}), claims=claims)
    blob = seal(payload)
    if len(blob) > MAX_EVIDENCE:
        raise ValueError("evidence size limit exceeded")
    return blob


def export_comparison_evidence(path):
    """Export independently checked two-group comparisons and insertion breakpoints."""
    from kivrenza_comparison_verify import MAX_PROGRAM, read_limited
    path = Path(path)
    return _export_comparison(read_limited(path, MAX_PROGRAM), path.parent)


def _export_comparison(source, base):
    from kivrenza_comparison_verify import (FORMAT, MAX_CSV, MAX_EVIDENCE,
        parse_program, read_limited, recompute, seal, require)
    filename, spec = parse_program(source)
    candidate = base / filename
    if isinstance(base, Path):
        require(candidate.resolve().parent == base.resolve(), "CSV must be beside the program")
        raw = read_limited(candidate, MAX_CSV)
    else:
        raw = candidate.read_bytes()
        require(len(raw) <= MAX_CSV, "CSV size limit exceeded")
    expected = recompute(source, raw)
    report = _execute(source, base, 1)
    # Project only exact claims, not the engine-specific status text,
    # group fingerprints or per-measure internal digests.
    actual_spec = {k: report[k] for k in ("group", "field", "target", "reference", "operator")}
    actual_spec["measures"] = list(report["answers"])
    actual_spec["trial"] = (dict(limit=report["trial"]["limit"],
                            value=str(number(report["trial"]["value"]))) if report["trial"] else None)
    answers = {}
    for stat, item in report["answers"].items():
        result = {k: item[k] for k in ("holds", "values")}
        if actual_spec["trial"] is not None:
            result["minimum"] = item["minimum"]
            if item["minimum"]:
                result.update({k: item[k] for k in ("previous", "current", "outcome")})
        answers[stat] = result
    actual = dict(format=FORMAT, program_sha256=report["program_sha256"],
                  csv_sha256=report["csv_sha256"], comparison=actual_spec,
                  result=dict(counts=report["counts"], answers=answers,
                              disagreement=report["disagreement"]))
    blob = seal(actual)
    require(len(blob) <= MAX_EVIDENCE, "comparison evidence size limit exceeded")
    require(blob == seal(expected), "independent comparison replay disagrees with interpreter")
    return blob


def main():
    if sys.argv[1:3] == ["strategy", "explain"]:
        from kvz_strategy_explain import main as explain
        return explain(sys.argv[3:])
    if sys.argv[1:3] == ["strategy", "verify-explanation"]:
        from kvz_strategy_explain_verify import main as verify_explanation
        return verify_explanation(sys.argv[3:])
    parser = argparse.ArgumentParser(description=__doc__,
        epilog="Use 'kivrenza strategy explain --help' or 'kivrenza strategy verify-explanation --help'.")
    parser.add_argument("program")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--portable-evidence", type=Path, metavar="FILE", help="auto-select verified detached evidence for a supported program")
    output.add_argument("--evidence", type=Path, metavar="FILE", help="create a new reversal evidence file")
    output.add_argument("--comparison-evidence", type=Path, metavar="FILE", help="create independently verifiable statistical comparison evidence")
    output.add_argument("--provenance", type=Path, metavar="FILE", help="create independently verifiable series provenance")
    parser.add_argument("--include-csv", action="store_true", help="embed the entire original CSV in evidence")
    output.add_argument("--verify", metavar="REPORT", help="recompute a saved pipeline, model, challenge, within or explore report")
    output.add_argument("--check", action="store_true", help="validate by running against the actual inputs")
    output.add_argument("--expand", action="store_true", help="show the explicit claim behind a short removal challenge")
    output.add_argument("--ir", action="store_true", help="show a removal plan without opening data")
    output.add_argument("--inspect", action="store_true", help="describe source structure without opening inputs")
    output.add_argument("--plan", action="store_true", help="preview CSV execution strategy without opening data")
    output.add_argument("--format", action="store_true", help="print formatted source without executing it")
    output.add_argument("--json", action="store_true")
    output.add_argument("--guarded", action="store_true", help="process-supervised JSON execution outcome")
    parser.add_argument("--timeout-ms", type=int, help="guarded wall-clock deadline (default 30000)")
    parser.add_argument("--max-work", type=int, help="guarded logical-work budget for CSV comparisons")
    parser.add_argument("--max-report-bytes", type=int, help="guarded compact report size limit (default 8 MiB)")
    output.add_argument("--performance", action="store_true", help="live phase events on stderr and profiled JSON on stdout")
    output.add_argument("--table", action="store_true", help="grouped results as exact UTF-8 CSV")
    output.add_argument("--fields", action="store_true", help="UTF-8 CSV of result paths and values")
    parser.add_argument("--workers", type=int, help="world processes (default up to 4)")
    parser.add_argument("--index-mib", type=int, default=16,
                        help="estimated unique-key memory threshold in MiB (0 forces temporary SQLite)")
    args = parser.parse_args()
    if not args.guarded and any(x is not None for x in (args.timeout_ms, args.max_work, args.max_report_bytes)):
        parser.error("execution limits require --guarded")
    if args.guarded and args.include_csv:
        parser.error("--guarded cannot export evidence")
    if args.guarded and args.workers not in (None, 1):
        parser.error("--guarded uses one worker")
    if args.guarded:
        from kvz_guard import guarded_run, DEFAULT_REPORT_LIMIT
        try:
            outcome = guarded_run(args.program,
                timeout_ms=30000 if args.timeout_ms is None else args.timeout_ms,
                max_work=args.max_work,
                max_report_bytes=DEFAULT_REPORT_LIMIT if args.max_report_bytes is None else args.max_report_bytes,
                index_mib=args.index_mib)
        except ValueError as error:
            parser.error(str(error))
        print(json.dumps(outcome, indent=2))
        if outcome["status"] != "completed":
            raise SystemExit(3 if outcome["status"] == "interrupted" else 2)
        return
    if args.include_csv and not args.evidence:
        parser.error("--include-csv requires --evidence")
    if args.index_mib < 0:
        parser.error("--index-mib must be nonnegative")
    if args.workers is not None and args.workers < 1:
        parser.error("workers must be positive")
    try:
        if args.portable_evidence:
            from kivrenza_evidence import export
            blob = export(args.program)
            with args.portable_evidence.open("xb") as out:
                out.write(blob)
            print("Portable evidence exported. Keep the original inputs for independent replay.")
            print("SHA-256", hashlib.sha256(blob).hexdigest())
            return
        if args.comparison_evidence:
            blob = export_comparison_evidence(args.program)
            with args.comparison_evidence.open("xb") as out:
                out.write(blob)
            print("Exact comparison evidence exported. Keep the original program and CSV.")
            print("SHA-256", hashlib.sha256(blob).hexdigest())
            return
        if args.provenance:
            blob = export_provenance(args.program)
            with args.provenance.open("xb") as out:
                out.write(blob)
            print("Exact series provenance exported. Keep the original program and modules for verification.")
            print("SHA-256", hashlib.sha256(blob).hexdigest())
            return
        if args.evidence:
            blob = export_evidence(args.program, args.include_csv)
            with args.evidence.open("xb") as out:
                out.write(blob)
            print("Full CSV embedded" if args.include_csv else "CSV excluded. Keep the original for replay.")
            print("SHA-256", hashlib.sha256(blob).hexdigest())
            return
        if args.expand:
            from kvz_frontend import expand_challenge
            print(expand_challenge(Path(args.program).read_text(encoding="utf-8-sig")), end="")
            return
        if args.ir:
            program = Path(args.program).read_text(encoding="utf-8-sig")
            print(json.dumps(lower(parse_source(program)).describe(), indent=2))
            return
        if args.inspect:
            print(json.dumps(inspect_source(Path(args.program).read_text(encoding="utf-8-sig")), indent=2))
            return
        if args.plan:
            from kvz_source import statements
            from kvz_stream import plan
            lines = list(statements(Path(args.program).read_text(encoding="utf-8-sig")))
            mode = plan(lines)
            if mode:
                unique = any(re.fullmatch(r"\w+\s+(?:is\s+)?unique", line) for _, line in lines)
                passes = "two passes with key counts" if unique else "one pass"
                print(f"Streaming CSV | {passes} | group {mode}")
                if unique:
                    strategy = f"spill above approximately {args.index_mib} MiB" if args.index_mib else "temporary SQLite"
                    print(f"Unique keys | {strategy} | one update and up to one lookup per key per row")
            elif lines and lines[0][1].startswith("take"):
                print("Buffered CSV | up to 10000 records per input")
            else:
                print("No CSV pipeline detected")
            return
        if args.format:
            from kvz_source import format_source
            print(format_source(Path(args.program).read_text(encoding="utf-8-sig")), end="")
            return
        with index_budget(args.index_mib):
            if args.performance:
                from kvz_performance import profile
                result = profile(lambda: run(args.program, args.workers),
                                 lambda message: print(message, file=sys.stderr, flush=True))
                print(json.dumps(result, indent=2))
                return
            r = run(args.program, args.workers)
        if args.table:
            out = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", newline="")
            try:
                csv.writer(out).writerows(table_rows(r))
                out.flush()
            finally:
                out.detach()
            return
        if args.check:
            audit = r.get("pipeline", {}).get("contract")
            if audit and audit["quarantined"]:
                raise ValueError(f"input check failed: {audit['quarantined']} quarantined rows, "
                                 f"{audit['violations']} violations. Run without --check for details.")
            print("OK: program ran successfully with the supplied inputs.")
            return
        if args.verify:
            if not {"edits","within","explore","results","pipeline"}.intersection(r):
                raise ValueError("--verify requires a pipeline, model, challenge, within or explore audit")
            saved = json.loads(Path(args.verify).read_text(encoding="utf-8-sig"))
            if json.dumps(saved, sort_keys=True) != json.dumps(r, sort_keys=True):
                raise ValueError("Report mismatch: check program, data and edits")
            print("Verified: source, data and recomputed report match.")
            return
    except (ValueError, OSError, csv.Error) as error:
        parser.error(str(error))
    if args.fields:
        buf = io.StringIO(newline="")
        writer = csv.writer(buf)
        writer.writerow(["path", "value"])
        writer.writerows(_fields(r))
        sys.stdout.buffer.write(buf.getvalue().encode("utf-8"))
        return
    if args.json:
        print(json.dumps(r, indent=2))
        return
    if "paired" in r:
        from kvz_paired import display
        display(r)
        return
    if "answers" in r:
        from kvz_ask import display
        display(r)
        return
    if "effect" in r:
        from kvz_effect import display
        display(r)
        return
    if "worlds" in r:
        from kvz_worlds import display
        display(r)
        return
    if "pipeline" in r:
        table = r["pipeline"]
        audit = table.get("contract")
        if audit:
            print(f"Checked {audit['checked']} | accepted {audit['accepted']} | "
                  f"quarantined {audit['quarantined']} | violations {audit['violations']}")
            for item in audit.get("impact", {}).values():
                print(f"Group {item['group']!r} | accepted {item['accepted']} | rejected {item['rejected']}")
            if audit["explain"]:
                for index in sorted(audit["rejected"], key=int):
                    issues = audit["rejected"][index]
                    print(f"Row {index}: " + ", ".join(
                        f"{audit['rules'][line]['rule']} ({reason})" for line, reason in issues.items()))
                for reason, advice in audit.get("suggestions", {}).items():
                    print(f"Review {reason}: {advice}")
        link = table.get("connection")
        if link:
            print(f"{link['source']} | matched source rows {link['matched']}, "
                  f"unused lookup rows {link['unused']}")
        if "profile" in table:
            from kvz_profile import display
            display(table["profile"])
            return
        if "learning" in table:
            from kvz_learn import display
            display(table["learning"])
            return
        if "forecast" in table:
            from kvz_forecast import display
            display(table["forecast"])
            return
        if "investigation" in table:
            from kvz_investigate import display
            display(table["investigation"])
            return
        if "goal" in table:
            goal = table["goal"]
            print(f"Total {goal['measure']} {goal['comparison']} {goal['target']} | {goal['status']}")
            risk = goal.get("risk")
            if risk:
                def display(x):
                    return f"{float(Fraction(x)):.4f}"
                print(f"Normal total | SD {risk['sd']} | requested {risk['confidence']:.4%}")
                print(f"Required mean {display(risk['required_mean'])} | chosen mean {display(goal['total'])}")
                print(f"Success {risk['chosen']['success']:.6%} | failure {risk['chosen']['failure']:.6%}")
                if "minimum_pct" in risk:
                    print(f"Smallest qualifying maximum adjustment: {display(risk['minimum_pct'])}%")
                else:
                    print(f"Required mean shortfall: {display(goal['remaining'])}")
                for key, item in goal["adjustments"].items():
                    print(f"{key}: {display(item['percent'])}% | effect {display(item['effect'])}")
                if goal["explain"]:
                    print(f"One-sided bound {display(risk['chosen']['bound'])} | fixed uncertainty across all plans")
                if goal["visual"] or goal["explain"]:
                    plans = [("Original", risk["original"]), ("Chosen", risk["chosen"])]
                    plans.extend((k+" alone",v["risk"]) for k,v in goal["alternatives"].items())
                    for label, plan in plans:
                        bar = "#"*round(32*plan["success"]) if goal["visual"] else ""
                        print(f"{label:18} {plan['success']:9.4%} {bar}")
                return
            print(f"Original {goal['original']} | recomputed {goal['total']} | remaining {goal['remaining']}")
            for key, item in goal["adjustments"].items():
                print(f"{key}: {float(Fraction(item['percent'])):+.6f}% | effect {item['effect']}")
            if goal["explain"]:
                print(f"Largest absolute adjustment {goal['max_change_pct']}% | limit {goal['limit_pct']}%")
                if goal["status"] == "infeasible":
                    print("Best attainable result shown. The target is outside the allowed range.")
            for key, item in goal.get("alternatives", {}).items():
                print(f"{key} alone ({float(Fraction(item['percent'])):+.6f}%): {item['total']} | " + ("target met" if item["feasible"] else "target missed"))
            if goal["visual"]:
                zero = round(goal["scale"]["zero"]*32)
                labels = ["Original", "Combined"] + [f"{k} alone" for k in goal["alternatives"]]
                for i, label in enumerate(labels):
                    end = round((goal["scale"]["zero"]+goal["bars"][str(i)])*32)
                    bar = " "*min(zero,end)+"#"*max(0,zero-end)+"|"+"#"*max(0,end-zero)
                    print(f"{label:18} {bar}")
            return
        if "simulation" in table:
            sim = table["simulation"]
            print(f"Total {sim['measure']} across {sim['count']} rows")
            for key in ("original", "scenario"):
                bar = ""
                if sim["visual"]:
                    scale = sim["scale"]
                    zero = round(scale["zero"] * 32)
                    end = round((scale["zero"] + scale[key]) * 32)
                    bar = " " * min(zero, end) + "#" * max(0, zero-end) + "|" + "#" * max(0, end-zero)
                print(f"{key:10} {sim[key]:>12}  {bar}")
            print("Change:", sim["delta"])
            if sim["percent"] is not None:
                print(f"Relative change: {float(Fraction(sim['percent'])):.2f}%")
            for key, value in sim.get("effects", {}).items():
                print(f"{key} alone: {value}")
            if "interaction" in sim:
                print("Interaction:", sim["interaction"])
            return
        if "ranking" in table:
            rank = table["ranking"]
            print(f"{rank['operation']}({rank['column']}) | {rank['first']} {rank['first_value']} "
                  f"vs {rank['second']} {rank['second_value']} | gap {rank['gap']}")
            if "stability" in rank:
                audit = rank["stability"]
                print(f"First place: {audit['status']} | {audit['tested']} single deletions tested")
                if audit.get("affected_rows"):
                    print("Rows that change or prevent comparison:", audit["affected_rows"])
                if "worst" in audit:
                    w = audit["worst"]
                    print(f"Smallest comparable margin {w['margin']} without row {w['source_row']} "
                          f"against {w['rival']}")
            if "single_change" in rank:
                change = rank["single_change"]
                print(f"One way to tie: change {change['column']} in row {change['source_row']} "
                      f"by {change['delta']} with groups and filters fixed.")
        if "chart" in table:
            chart = table["chart"]
            print(f"{chart['measure']} by {chart['group']} | # = 1/36 of scale, | = zero")
            zero = round(chart["zero"] * 36)
            for record in table["rows"].values():
                end = round((chart["zero"] + record["bar"]) * 36)
                bar = (" " * min(zero, end) + "#" * max(0, zero-end) + "|" +
                       "#" * max(0, end-zero) + " " * (36-max(end, zero)))
                fields = record["values"]
                print(f"{bar} {fields[chart['group']]} {fields[chart['measure']]}")
            if not chart["evidence"]:
                return
        counts = table.get("evidence") == "counts" or "source_count" in next(iter(table["rows"].values()), {})
        print(table["columns"] + (" | source count" if counts else " | source rows") + (" | lookup rows" if link else ""))
        for record in table["rows"].values():
            trace = " | " + record["lookup_rows"] if link else ""
            print(", ".join(record["values"].values()) + " | " + record["source_count" if counts else "source_rows"] + trace)
        print(f"{len(table['rows'])} output rows")
        return
    if "results" in r:
        if r.get("functions"):
            print("Functions:", ", ".join(r["functions"]))
        if r["results"]:
            print("Normal model | mean +/- standard deviation")
        for name, item in r["results"].items():
            if item["type"] == "probability":
                print(f"{name}: {item['value']:.6%}")
            else:
                print(f"{name}: {item['mean']} +/- {item['sd']:.8g}")
        def show_trace(info, indent):
            title = f"{info['function']} | " if "result" in info else ""
            print(f"{indent}{title}{info['source']} line {info['return_line']} | {info['formula']}")
            for key, x in info["inputs"].items():
                print(f"{indent}{key} = {x['mean']} +/- {x['sd']:.8g}")
            for guard in info["passed"]:
                print(f"{indent}Passed: {guard}")
            for child in info.get("calls", []):
                show_trace(child, indent+"  ")
            if "result" in info:
                x = info["result"]
                print(f"{indent}Returned {x['mean']} +/- {x['sd']:.8g}")

        def show_record(record):
            for d in record.get("decisions", {}).values():
                print(f"  {d['condition']} -> {d['passed']}")
            for item in record.get("outputs", {}).values():
                if item["type"] == "text":
                    print(item["value"])
                elif item["type"] == "probability":
                    print(f"{item['label']}: {item['value']:.6%}")
                else:
                    print(f"{item['label']}: {item['mean']} +/- {item['sd']:.8g}")
                if "explanation" in item:
                    show_trace(item["explanation"], "  ")
        show_record(r)
        for name, info in r.get("history", {}).items():
            if "origin" in info:
                origin = info["origin"]
                print(f"{name} uses windows of {origin['width']} from {origin['series']} on line {origin['line']}")
                for i, x in enumerate(origin["inputs"], origin.get("start", 1)):
                    print(f"  {origin['series']}[{i}] = {x['mean']} +/- {x['sd']:.8g}")
            if "expressions" in info:
                trace = info["expressions"]
                def terms(x):
                    return ", ".join(f"{key}={value}" for key, value in x.items()) or "none"
                print(f"{name} | expression provenance from {trace['source_series']} (line {trace['source_line']})")
                for item in trace["inputs"]:
                    print(f"  Input {item['position']}: {item['expression']} = {item['mean']} | noise: {terms(item['coefficients'])}")
                for scalar in trace["scalars"]:
                    formula = " +/- ".join(scalar['expressions']) if scalar['kind'] == "uncertain" else scalar['expressions'][0]
                    print(f"  Line {scalar['line']} | {scalar['name']} = {formula} | noise: {terms(scalar['coefficients'])}")
                for function in trace["functions"]:
                    print(f"  {function['source']}:{function['return_line']} | {function['name']}({', '.join(function['parameters'])}) = {function['expression']}")
                    for guard in function['requires']:
                        print(f"    require {guard}")
                for out in trace["output_coefficients"]:
                    print(f"  Output {out['position']} | noise: {terms(out['coefficients'])}")
            for stage in info.get("dependencies", []):
                via = f" = {stage['function']} across {stage['input']}" if "function" in stage else ""
                print(f"  Line {stage['line']} | {stage['series']}{via} ({stage['count']} values)")
        for table in r.get("tables", {}).values():
            print(f"{table['source']} | {len(table['rows'])} rows")
            for tally in table["counts"].values():
                print(f"{tally['condition']} | {tally['passed']} true, {tally['failed']} false")
            for index, record in table["rows"].items():
                print(f"Row {index}")
                show_record(record)
        return
    a, b = r["target"], r["reference"]
    print(f"{r['claim']} | {r['statistic']} {r['field']}: {a} ({r['values'][a]}) "
          f"{r['operator']} {b} ({r['values'][b]})")
    if "edits" in r:
        minimum = r["minimum"] if r["minimum"] is not None else "outside budget or infeasible"
        if "minimum_retained" in r and r["minimum"] is None:
            minimum = "none permitted"
        print(f"{r['status']} | budget {r['limit']} | minimum {minimum}")
        if "minimum_retained" in r:
            unit = r.get("unit", "records")
            size = r.get("target_people", r["counts"][a])
            print(f"Target retained {r['remaining_target']} of {size} {unit} | "
                  f"required {r['minimum_retained']} | permitted removals {r['effective_limit']}")
        for edit in r["edits"].values():
            suffix = f" to {edit['to']}" if "to" in edit else ""
            if "record" in edit:
                if "person_number" in edit:
                    print(f"  Person #{edit['person_number']} | record {edit['record']} (value {edit['value']})")
                    continue
                print(f"  Hypothetical removal of record {edit['record']} (value {edit['value']})")
                continue
            print(f"  {edit['action']} {edit['count']} x {edit['value']}{suffix}")
        if r.get("replayed"):
            if r["first_tie"] is not None:
                print(f"Tie after {r['first_tie']} removals")
            print(f"Replayed on a copy. Target mean {r['current']}, reference {r['values'][b]}.")
            return
        if r["minimum"]:
            print(f"One edit earlier: {r['previous']}. Final: {r['current']} ({r['outcome']}).")
        else:
            print(f"Target mean after {r['tested_edits']} edits: {r['current']}")
        return
    print(f"Adding up to {r['limit']} rows at {r['added_value']} to {a}: {r['status']}")
    if r["minimum"]:
        print(f"First failure at {r['minimum']} added rows ({r['outcome']}). "
              f"Value one row earlier: {r['previous']}. New value: {r['current']}.")


if __name__ == "__main__":
    main()
