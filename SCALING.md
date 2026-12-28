# Streaming grouped summaries

Which region earned the most profit across all six sales? Run
`python kivrenza.py scale.kvz` with the supplied [sales.csv](sales.csv).

```text
take "sales.csv"

derive profit = revenue - cost

summarise by region {
    total = sum(profit)
    average = mean(profit)
}

rank total descending
reveal totals
```

| Region | Profit | Average | Records |
| --- | ---: | ---: | ---: |
| North | 1250 | 625 | 2 |
| South | 1150 | 575 | 2 |
| West | 1120 | 560 | 2 |

Change `reveal totals` to `reveal` to see the records behind each result.
North comes from records 1 and 4 after the header. A quoted multiline
field belongs to one record. Filters retain original record numbers.

## When Kivrenza streams

Run `python kivrenza.py scale.kvz --plan`. This previews statement shape
without reading data or validating expressions. Use `--check` for a full run.

A single CSV take, optional keep and derive steps, one summarise by
block using sum, mean, min or max, an optional rank and a final reveal
or reveal totals can run in one pass. Each requested numeric field is
parsed once per retained record during aggregation. Sum and mean share
an exact accumulator. Groups keep first-seen order, including rank ties.
The CSV digest covers original bytes including the BOM and line endings.
Multiple errors may surface in different order because records are
processed one at a time. A failure returns no partial report.

* `reveal` preserves source_rows. Its output grows with retained records.
* `reveal totals` replaces source_rows with source_count as a decimal
  string. Storage depends on group count, measures, numeric precision and
  record width. Grouping by a unique ID can still exhaust memory.
* [Contracts](IMPACT.md) can stream before a grouped summary.
* Median, joins, fill, charting and modelling use the buffered
  path with a 10,000-record limit per CSV. These plans reject reveal totals.
  Playground uploads still occupy memory and retain the 2 MB limit.

## Reproduce the comparison

Run `python benchmark_stream.py` from the repository root. To include
the earlier engine, pass a trusted copy of kvz_pipeline.py from commit
7cc8ab2 as the first argument. The script imports and executes that file.
Use normal Python settings so the equality assertions run.

Local Windows run with Python 3.14, three input columns, ten groups,
one decimal formula, two measures and descending rank. Times are medians
of three calls to analyse, including CSV reading and excluding fixture
generation, interpreter startup and JSON rendering. Peak traced Python
allocations come from a separate tracemalloc run and exclude process overhead.

| Rows | Path | Seconds | Peak MiB |
| ---: | --- | ---: | ---: |
| 10,000 | 0.29 buffered | 0.3001 | 5.611 |
| 10,000 | 0.30 buffered comparison | 0.1534 | 5.612 |
| 10,000 | 0.30 streaming with references | 0.2189 | 0.427 |
| 10,000 | 0.30 streaming with counts | 0.1945 | 0.304 |
| 100,000 | 0.30 streaming with counts | 1.9889 | 0.304 |

All three full reports matched at 10,000 rows. At 100,000 rows each
count and total matched an independent arithmetic formula. Both new
paths benefit from faster integer parsing. The buffered comparison ran
fastest at 10,000 rows. Streaming prioritises lower memory use.
These measurements cover one synthetic workload. Wide tables, many
distinct groups and long decimal values need separate measurements.
