# Adaptive vector batches

For large files, Kivrenza can group exact integers or two-place decimal
amounts with NumPy. Install the optional dependency from the project
directory with `python -m pip install ".[vector]"`. The ordinary
installation continues to work without NumPy.

```text
take "data.csv"
summarise by team {
    total = sum(amount)
    average = mean(amount)
}
rank total descending
reveal totals
```

Use `python kivrenza.py example.kvz --performance` with the program saved as
example.kvz and a sibling data.csv. The sample below stays small enough
for the scalar path. Run `python benchmark_batch.py` for the large case.

```csv
team,amount
A,1.20
B,-0.50
A,0.30
```

## Reading performance.batches

The planner considers direct summaries of one or more measured columns
using sum, mean or both, with reveal totals and up to 16 input columns.
Rank is optional. Contracts, filters, derived fields, extrema and full
record references continue through ordinary streaming. An empty batches
object means no batch decisions were recorded.

| Counter | Decision |
| --- | --- |
| vector | NumPy summed signed 64-bit integers or integer cents by group |
| startup | Cold multi-column file below 2 MiB, processed directly |
| small | Fewer than 1,024 records |
| format | Blank group or values outside a uniform integer or two-place decimal format |
| range | A partial sum might exceed the signed integer range |
| many_groups | Estimated vector setup and group merging cost at least as much as scalar processing |
| no_numpy | Optional library unavailable |

The last five decisions use the scalar engine. It validates every value
and retains source record numbers in errors. Batches can switch strategies
within a file. The input buffer targets at most 8,192 records and 262,144
decoded field characters. A larger individual record goes directly to
scalar processing. Group results and library overhead use additional memory.

Before vector addition, each absolute value must be at most
`floor((2^63 - 1) / batch_length)`. This conservative bound also covers
negative partial sums. The engine merges partial sums as Python integers,
aligning scales and dividing only at the end for an exact mean.
It preserves the order of first appearance for ties.

## Million-row comparison

The included benchmark generates ten groups with signed amounts between
-4.98 and 4.98. It runs the scalar reducer first and then the adaptive
engine against the same CSV. It checks full report equality and row counts.

| Path | Seconds | Process peak observed by end |
| --- | ---: | ---: |
| Scalar | 8.669 | 30.5 MiB |
| Adaptive | 4.160 | 46.4 MiB |

This single Windows run with Python 3.14 and NumPy 2.4.6 used 122 vector
batches and one final scalar batch of 576 records. Both measurements
share a process. The second peak includes earlier allocations and NumPy
loading. File caching may favour the second run. Timing excludes input
generation. Other shapes and machines can give different results.

Run `python -m unittest test_batch` to check mixed scales, overflow,
high cardinality, missing NumPy and malformed records.

## 0.38 planning

Run `python kivrenza.py portfolio.kvz --performance`. West has 11.50 in
sales across two records and five units. Its mean is 5.75. Each group
counts a record once even when the program requests several measures.

For multi-column summaries on local files below 2 MiB, a process without
NumPy already loaded skips batch setup. This preliminary heuristic uses
file bytes as a proxy for work. The startup counter represents one file.
Other counters represent batches. The decisions object gives row counts,
the number of measured fields and a reason. No input values are recorded
in decisions.

For n records, g groups and w distinct measured fields, the heuristic
compares scalar work n(2+2w) with vector work 1024+n(1+w)+g(4+4w).
These are relative weights, not calibrated timings. Each eligible field
can have its own scale. An unsafe field sends the entire batch through
exact scalar evaluation before any aggregate changes. Group codes and
counts are shared across fields.

An early Windows comparison with ten groups at 10,000 rows took 0.0604 s
scalar and 0.2335 s adaptive. At 100,000 rows it took 0.4165 s and
0.5128 s respectively. Each pair matched report hashes across four fresh
processes in alternating order. These observations motivated the startup
guard. The revised thresholds have no verified speedup yet. Repeat
benchmarking and full regression verification remain open after a
telemetry warning in the development environment. Review the environment
before running benchmark_planner.py.
