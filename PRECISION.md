# Exact decimal summaries

Run `python kivrenza.py precision.kvz` or choose Precision in the playground.

```text
take "precision.csv"
summarise by account {
    total = sum(amount)
    average = mean(amount)
    low = min(amount)
    high = max(amount)
}
rank total descending
reveal
```

Account A contains 9007199254740992.01 and -9007199254740992.
Their sum is 1/100 and their mean is 1/200. Account B contains 0.1,
0.20 and -0.300. Their sum is exactly zero. The example tests arithmetic
without prescribing how a business should round a half cent.

## How the engine handles mixed precision

Streaming sums, means, minima and maxima track a scale for each group
and measured column. For example, adding 1.25 and 0.003 first converts
125 hundredths to 1250 thousandths. The result is 1253 thousandths.
Previous extrema are rescaled too. Integer arithmetic avoids repeated
fraction simplification. Final results remain exact fractions.

The faster decimal path accepts signed and unsigned ASCII decimals up to
64 characters with one to 18 fractional digits. Other forms go through
the existing exact parser, including longer decimals, whitespace and
derived fractions. Invalid text still produces a record and column error.
No new dependencies or syntax are required. Preserve original decimal
strings upstream. Currency conversion and rounding remain separate concerns.

## Measurements

Run `python benchmark_decimal.py` with Rscript on PATH or pass its path
as the first argument. NumPy is optional and only used for the vector
experiment. Each implementation reads the same generated 100,000-row
CSV, with ten groups and two decimal places. The timings are median
seconds across three runs in warm interpreters on one Windows machine.
All ten totals and counts matched.

| Workflow | Seconds |
| --- | ---: |
| Base R with vectorised text conversion | 0.1100 |
| NumPy integer vector experiment | 0.1975 |
| SQLite including import through Python | 0.3840 |
| Python Decimal with CSV dictionary reader | 0.4267 |
| Kivrenza streaming summary | 0.7815 |

The R, SQLite and NumPy conversions assume exactly two decimal places.
The NumPy experiment loads the whole file and relies on small bounded
integers. It cannot safely replace the general streaming path. Kivrenza
also hashes input and builds an audit report. Concurrent checks can
affect elapsed times. These results describe this fixture only.

A separate comparison alternated the v0.35 stream module from commit
92c63ab and the new module on the same fixture, three runs each.
Full reports matched. Median times were 1.976 and 0.774 seconds.
Run `python -m unittest test_decimal` for exact comparisons against
the buffered implementation on mixed scales, large values, derived
fractions and shuffled inputs.
