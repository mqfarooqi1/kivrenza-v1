# Explore | Kivrenza 0.12

[Language guide](GUIDE.md) · [Question syntax](ASK.md) · [Example](explore.kvz)

Which way of grouping the observations changes the interpretation of the average?
Use **Explore** in the local playground or run `python kivrenza.py explore.kvz`.

```kivrenza
from "service.csv"
ask mean, median of days by year
is 2026 below 2025?
explore clinic, shift, channel at least 2 each
```

## Read the result

The synthetic sample has 10 observations in each year. Average waiting time
falls from 21 to 10 days. In every clinic it rises by one day. The reason
these descriptions can coexist is that the shorter-wait clinic's share
increases from 20% to 80%.

| Split | Within groups | Change in mix | Interpretation |
|---|---:|---:|---|
| Clinic | +1 day | -12 days | Both clinics move against the pooled trend. |
| Shift | -11 days | 0 days | The shift proportions stay the same. |
| Channel | unavailable | unavailable | The phone group has only one 2026 row. |

Each complete row accounts for the *same* -11 days. Never add the rows.
Lowering the minimum to one admits channel, with correspondingly weaker
coverage. A minimum count is a screening rule, not a statistical test.

## Syntax and scope

```ebnf
explore = "explore" name { "," name } [ "at" "least" integer "each" ]
```

Place this line immediately after the comparison. Include mean in the
measure list. The positive minimum defaults to one per group. The columns
must be distinct from each other, the group and the measure. Labels match
exactly. Missing labels in selected rows stop the analysis. The optional
try clause still runs independently for the overall question and each
eligible subgroup. It does not affect ranking.

Use `within clinic, shift` for joint clinic-by-shift combinations.
Use `explore clinic, shift` for two separate analyses. A single input
scan updates all requested partitions. Memory grows with the sum of their
distinct group, label and value combinations. Use categorical columns.

## Method and limitations

For every complete, nonconstant split, Kivrenza computes the symmetric
[within and mix decomposition](WITHIN.md). It ranks by absolute mix
contribution, in units of the outcome. Equal scores share rank and
alphabetical order breaks display ties. A large mix effect may exceed
the overall difference when the within component offsets it.

The ranking describes observed composition. It cannot establish causes,
measure statistical significance, or determine independent importance.
Overlapping and duplicated predictors can give identical explanations.
Explore is a screening tool. Confirm promising patterns on separate data.

### Can one observation change the direction?

For a mean m of n observations, deleting x leaves m + (m - x)/(n - 1).
The expression is linear in x, so checking the lowest and highest values
on each side gives the exact extremes over all single deletions.
The example's gap after one deletion lies between -116/9 and -92/9 days.
Both endpoints are negative. The overall direction therefore survives
every single deletion. Each clinic separately has one side at the coverage
threshold, so one deletion can invalidate its coverage.

Stable means every such difference has the original strict sign. An original
tie has no strict sign. An insufficient cell is skipped. When an eligible
cell could drop below the minimum, Kivrenza flags fragile coverage instead
of asserting stability. The overall check requires one remaining observation
per side. These ranges are not confidence intervals.

## Inspect or verify the evidence

    python kivrenza.py explore.kvz --json > report.json
    python kivrenza.py explore.kvz --verify report.json

Use UTF-8 for the report. The JSON includes candidate ranks, counts,
per-measure answers and lower and upper deletion witnesses. Each witness
names the group and value to remove. Equal values are interchangeable.
The explore digest binds each marginal audit, not the association between
candidate columns. Full verification also checks raw source and CSV hashes.
Do not share reports containing sensitive values or small groups.

Python and SQLite accept rows in the order year, days, clinic, shift, channel
for this example. In R run `kivrenza_run("explore.kvz")` after sourcing kivrenza.R.
The optional database adapters require separate live integration testing.
