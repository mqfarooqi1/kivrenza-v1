# Editing and checking Kivrenza programs

[Check input data with expect and quarantine](CONTRACTS.md).

## Format without executing

Choose **Format** in the local playground. This changes the editor buffer.
Run the program again to refresh its report. On the command line use

```sh
python kivrenza.py chart.kvz --format
```

The command writes formatted source to standard output and leaves the file
alone. It can format a program even if its CSV has not arrived yet. It uses
four spaces per block, normalises typed declarations and preserves comments
and blank lines. Formatting is not a syntax check. Save to a different file
if using shell redirection. Verification includes source bytes, so regenerate
saved reports after editing a file.

## Check a program with its data

```sh
python kivrenza.py chart.kvz --check
```

This executes the program with its current inputs and suppresses the report.
Run it on trusted files. Success returns exit code zero. Missing files,
invalid expressions and failed relationship checks return an error.
Only evaluated branches and rows are checked at runtime. Empty input can
hide a data-dependent error. The command does not compare against an earlier
report. Use --verify for that.

Try changing derive to dervie in the Chart example. The diagnostic suggests
derive. A blank numeric field now suggests filtering or filling the column.
A date-shaped value used in arithmetic suggests days_between.

## Shared source rules

Model, pipeline, question, world and data programs share a scanner and
program classification. A # outside double quotes starts a comment.
A # inside a string remains part of the value. Braces in comments or
quoted strings do not change indentation. Line numbers include leading
blank lines in line-based diagnostics. The individual grammars still
parse their own statements and blocks.

Pipeline arithmetic binds names, exact decimal constants and allowed
arithmetic operators once per expression. It reads row values at execution.
The uncertainty evaluator continues to track shared measurement noise.

## Reproduce the performance check

Run `python benchmark_pipeline.py` from the repository. The benchmark
creates ten groups in memory, derives (x * 1.25 - y) / 2, sums by group,
ranks the results and checks the exact combined total after each run.
It records the median of five timed runs after one warm-up.

| Input | v0.19 median | v0.20 median |
| --- | ---: | ---: |
| 1,000 rows | 55.85 ms | 10.79 ms |
| 10,000 rows | 453.67 ms | 134.47 ms |

These are local Windows measurements for this workload. They exclude process
startup and browser rendering. Other workloads, including joins and
uncertainty models, can behave differently. The 10,000-row input limit remains.

## Compatibility

Run `python -B -m unittest`. The source tests compare the 17 bundled
playground reports with SHA-256 digests captured on v0.19 before the
changes. They also check formatting twice and rerun each formatted program,
ignoring only the source hash when comparing those results.
