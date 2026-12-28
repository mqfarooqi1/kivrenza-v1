# Duplicate checks on large files

Run these commands from the repository root.

```sh
python kivrenza.py impact.kvz --plan --index-mib 8
python kivrenza.py impact.kvz --index-mib 8
python kivrenza.py impact.kvz --index-mib 0
```

The same orders are accepted in both runs. The first command previews
the strategy without opening the CSV. Eligible [streaming contracts](IMPACT.md)
with uniqueness read the CSV twice. For one unique column and a million
records, plan for a million count updates and up to a million lookups.
Repeated rules on a column share count updates but evaluate separately.
This estimate leaves out migration, aggregation and rendering.

## Choosing a threshold

* The default is 16 MiB across all unique columns in a streaming run.
  Kivrenza estimates Python dictionary, key and count sizes after each new
  key. Once the estimate exceeds the threshold, all columns move to a
  single temporary SQLite database. Existing counts move with them.
* Zero forces migration on the first key. Negative thresholds are rejected.
  Without a uniqueness rule, Kivrenza creates no index database.
* The threshold is approximate. It excludes SQLite buffers, migration
  overhead, group results, source references and rejected row details.
  Use `reveal totals` to omit source references. Buffered plans retain
  their existing limits and do not use this setting.

The temporary database can store original identifiers on local disk.
Use suitable temporary storage for sensitive data. SQLite removes its
temporary database on normal close, including handled errors. This does
not guarantee secure erasure or cleanup after a process crash. A database
failure stops the analysis.

## Python

```python
from kivrenza import index_budget, run

with index_budget(8):
    result = run("impact.kvz")
```

The context restores the prior setting on exit. Storage choices stay
outside the report so full results can be compared across thresholds.

## Reproduce the experiment

Run `python benchmark_index.py` with enough RAM for the in-memory baseline.
It creates a temporary CSV with ten groups and one million records,
then compares complete reports, including the input hash and rejected IDs.
The first and last IDs match. Both rows must be excluded.

Local single-run observations on Windows with Python 3.14, including
other checks running concurrently. The 256 MiB threshold kept all keys
in memory and took 35.115 seconds. The 16 MiB default migrated once
and took 49.960 seconds. Both reports matched with 999,998 accepted
records. These are configured thresholds. Peak memory was not measured.
