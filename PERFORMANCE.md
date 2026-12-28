# Measuring Kivrenza execution

```sh
python kivrenza.py impact.kvz --performance
python kivrenza.py impact.kvz --performance --index-mib 0
```

Phase events go to standard error as execution progresses. Standard
output contains JSON with two objects. Compare `report` for equality
and inspect `performance` for costs. Keep using `--json` for files that
go directly to `--verify`. Profiling is opt-in.

| Field | Interpretation |
| --- | --- |
| seconds | Wall time for the operation, excluding final JSON rendering |
| stage_seconds.indexing | First CSV pass for unique keys, including migration |
| stage_seconds.grouping | Streaming pass including validation, filtering and aggregation |
| stage_seconds.other | Remaining time including source reading, preparation and report construction |
| largest_stage | Largest measured interval. Other may include many operations |
| process_peak_bytes | Lifetime high-water mark for the current process, including startup, excluding child processes. Null when unavailable |
| sqlite_index_bytes | SQLite page count times page size at close. Excludes journals and other temporary files |
| recommendations | Conditional suggestions based on observed storage, references and rejections |

Streaming plans separate grouping and indexing. Statistical rank questions
also measure frequency-index construction as described below. Use a fresh process per memory
comparison. SQLite page bytes indicate logical database size and may
differ from physical disk usage. Recommendations do not change a run.

## Two ways to run the same validation

Using `benchmark_validation.generate` with 100,000 rows and its SOURCE
program ending in `reveal totals`, two fresh Windows Python 3.14
processes returned identical reports. Each rejected the first and last
record for a duplicate ID. Observations are single runs.

| Threshold | Seconds | Peak process MiB | SQLite index bytes |
| --- | ---: | ---: | ---: |
| 16 MiB | 3.402 | 35.4 | 0 |
| 1 MiB | 5.382 | 28.4 | 1,323,008 |

Grouping took 2.824 and 4.429 seconds respectively. Lowering the
threshold reduced peak memory here and increased elapsed time.

## Grouping 100,000 integer amounts

Run `python benchmark_compare.py` with Rscript on PATH or give its
executable path as the first argument. The script generates signed
integer cents in ten groups. Each implementation reads the CSV and
computes sums and counts. All ten pairs matched across implementations.

| Implementation | Median seconds over three runs |
| --- | ---: |
| Base R read.csv, tapply and table | 0.070 |
| Python csv.DictReader and dictionary | 0.284 |
| SQLite via Python, including in-memory import | 0.389 |
| Kivrenza streaming with reveal totals | 0.480 |

Measurements exclude interpreter startup and fixture generation.
Kivrenza also hashes the CSV and builds an audit report. SQLite includes
Python CSV parsing and insertion. Other checks ran concurrently. This
compares four specific workflows on one machine. It cannot establish
a general speed ranking.

A separate interleaved test on the same data swapped only the streaming
implementation from commit 9566943 for the new one. Three runs each gave
medians of 1.529 and 0.515 seconds with equal full reports. Kivrenza now
accumulates integer tokens directly and converts to exact fractions
when needed. Decimal-heavy inputs may see less benefit.


## Shared exact rank indexes in 0.61

Previously each quantile reconstructed the sorted frequency distribution.
Now the interpreter builds one cumulative-count index per group and reuses
it across median, min, max, all percentiles and the corresponding
hypothetical insertion curves. For d distinct values, the index costs
O(d log d) to sort and O(d) additional storage; an individual rank lookup
costs O(log d). Virtual insertions are not materialised. Exact Fraction
interpolation, evidence fingerprints and full result semantics are unchanged.
Subgroup questions use local rank indexes for qualifying cells; mean/sum-only
queries and removal-only workloads avoid rank allocation.

The optional performance report adds `rank_index.builds`,
`rank_index.distinct_values` and `rank_index.observations` (all zero when
no index is built). Totals count every constructed index, including
subgroup indexes which may count an observation again. `frequency_index`
includes primary group sorting, fingerprinting and index construction; for
subgroups it measures local rank-index construction. Profiling is not
part of evidence or report fingerprints.

### Reproducible comparison with 0.60

Run from the 0.61 checkout with a separate 0.60 checkout:

    python benchmark_quantiles.py --baseline ../kivrenza-060 --rows 20000 --repeats 3 --output results.json

The benchmark alternates fresh processes, uses fixed-seed synthetic CSVs,
compares the entire canonical report across both versions, and records raw
timings and input/report hashes. On Windows AMD64, CPython 3.14.10:

| Workload | 0.60 median (s) | 0.61 median (s) | Ratio (old/new) |
| --- | ---: | ---: | ---: |
| 31 measures, distinct values | 3.455 | 0.399 | 8.67x |
| 31 measures, 31 distinct values per group | 0.063 | 0.051 | 1.23x |
| Mean/sum only, distinct values | 0.408 | 0.408 | 1.00x |

All 18 runs produced matching full-report hashes within their scenario.
Two indexes replaced repeated sorting on the percentile workloads; the
control constructed none. Median process high-water memory was about
33.1 MiB before and 33.6 MiB after for the distinct-heavy workload. Results
are recorded in [benchmark_quantiles_results.json](benchmark_quantiles_results.json).
These are three observations per engine and scenario, not external
validation or a general ranking against other languages. Timing excludes
interpreter startup and final JSON serialisation. Storage scales with
distinct values, not the virtual insertion limit.
