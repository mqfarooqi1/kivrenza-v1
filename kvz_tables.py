"""Exact tabular interchange for one-source Kivrenza summaries."""
import csv
from decimal import Decimal
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from kvz_source import statements
from kvz_stream import plan


def _cell(value):
    if value is None:
        return ""
    if isinstance(value, str) or type(value) is int:
        return str(value)
    if isinstance(value, Decimal) and value.is_finite():
        return format(value, "f")
    raise ValueError("supply text, integer, finite Decimal or None. Use decimal text for floats")


def run_table(program, columns, rows):
    """Bind a one-pass iterable of positional rows to the program's take."""
    from kivrenza import run_text
    lines = list(statements(program))
    if not plan(lines):
        raise ValueError("expected a streaming grouped summary")
    match = re.fullmatch(r'take\s+"([A-Za-z0-9_][A-Za-z0-9_ .-]*\.csv)"', lines[0][1])
    if not match:
        raise ValueError("expected a sibling CSV filename")
    names = list(columns)
    if not names or any(not isinstance(x, str) or not x for x in names) or len(set(names)) != len(names):
        raise ValueError("provide unique nonempty column names")
    with TemporaryDirectory() as directory:
        with (Path(directory) / match[1]).open("w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(names)
            for n, row in enumerate(rows, 1):
                if isinstance(row, (str, bytes, dict)):
                    raise ValueError(f"row {n}: expected positional fields")
                fields = list(row)
                if len(fields) != len(names):
                    raise ValueError(f"row {n}: expected {len(names)} fields")
                writer.writerow(map(_cell, fields))
        return run_text(program, base_dir=directory)


def run_cursor(program, cursor):
    """Consume a DB-API query result in fetch order. The caller owns the cursor."""
    if not cursor.description:
        raise ValueError("execute a query returning columns first")
    return run_table(program, [field[0] for field in cursor.description], cursor)


def table_rows(report):
    """Return a header followed by exact text rows with final evidence column."""
    table = report.get("pipeline", {})
    if "rows" not in table or not any(
            stage["step"] == "summarise" for stage in table["stages"].values()):
        raise ValueError("--table requires a grouped summary")
    names = table["columns"].split(", ")
    items = table["rows"].values()
    evidence = "source_count" if any("source_count" in item for item in items) else "source_rows"
    if not items and table.get("evidence") == "counts":
        evidence = "source_count"
    label = evidence
    while label in names:
        label = "_" + label
    yield [*names, label]
    for item in items:
        yield [*(item["values"][name] for name in names), item[evidence]]
