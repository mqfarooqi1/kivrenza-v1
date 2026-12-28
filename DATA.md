# Kivrenza data adapters | 0.10 preview

[0.11 subgroup comparisons](WITHIN.md)

The core runs without optional drivers. From the repository directory,
install the needed extras in a separate Python environment using
`python -m pip install ".[data]"` or choose arrow, duckdb or postgres
individually. These adapters are experimental. The local tests exercised
the protocols, but live optional driver compatibility remains unverified.

## One question, different inputs

```python
from pathlib import Path
import kivrenza
source = Path("ask.kvz").read_text()
print(kivrenza.run_rows(source, [(2025,20), (2026,10)]))
```

Each call below is an alternative. Supply a live connection, Arrow object
or local Parquet file with the columns specified in your program.

```python
kivrenza.run_arrow(source, table)
kivrenza.run_parquet(source, "appointments.parquet")
kivrenza.run_duckdb(source, duck_connection, "visits")
kivrenza.run_postgres(source, pg_connection, "visits", schema="reports")
```

The explicit source overrides the program path. Plain file execution
accepts a .parquet suffix for questions and statistical claims via PyArrow.
The playground only accepts CSV uploads. The effect form remains CSV-only.
Use separate schema and table names, consisting of ASCII identifiers.
Connections belong to the caller. PostgreSQL uses a named Psycopg cursor
in a non-autocommit transaction. End that transaction yourself. DuckDB uses
the supplied connection's current result. Use a dedicated connection.
Programs do not supply SQL text. Prefer read-only access to approved tables.

## Memory and precision

Default SQL fetch and Parquet batch size is 65,536 rows. Supplied Arrow
batches retain their existing sizes. SQL drivers can buffer their own
results. Numeric identifiers should be text if leading zeroes matter.
Use decimal or text values for exact quantities. Floats use their shortest
decimal spelling. Null pairs are rejected. Fingerprints cover the selected
values, independent of row order. csv_sha256 is null without a raw CSV.

CSV questions and claims now hash the original bytes during a single pass.
Counts are retained for each distinct value by selected group. Exact quantiles
use cumulative counts and binary search. Memory grows with distinct values.
A million unique values can still be expensive. The legacy SQLite aggregate
buffers rows. The effect form still reads the CSV into memory.

## Reproducible benchmark

Run `python benchmark_data.py` (Windows needs psutil). Optionally pass
checkout directories for comparison. Timing includes file reading, hashing
and evaluation but excludes input generation and Python startup.

| Rows | 0.9 seconds | 0.10 seconds | 0.9 peak MiB | 0.10 peak MiB |
|---:|---:|---:|---:|---:|
| 100,000 | 0.908 | 0.176 | 33.03 | 23.36 |
| 1,000,000 | 8.043 | 1.869 | 114.85 | 23.34 |

Single local runs on Windows, Python 3.14. Synthetic p90 claim with two
groups of 100 distinct values each. Both engines found the first failing
count of 55,556 for one million rows and returned identical evidence hashes.
Results are workload-specific. Peak process working set includes Python.

Run `python -m unittest -v test_data`. The live tests require the optional
drivers and a disposable PostgreSQL test database selected by KIVRENZA_TEST_DSN.
The PostgreSQL test creates a temporary table and rolls back its transaction.
