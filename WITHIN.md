# Within-group comparisons | Kivrenza 0.11

[Language guide](GUIDE.md) · [Question syntax](ASK.md) · [Example](within.kvz)

Run `python kivrenza.py within.kvz` or choose **Within** in the playground.

```kivrenza
from "clinics.csv"
ask mean, median of days by year
is 2026 below 2025?
within clinic at least 2 each
```

## How an average can be misleading

| Clinic | 2025 count | 2025 mean | 2026 count | 2026 mean | Change |
|---|---:|---:|---:|---:|---:|
| North | 2 | 5 | 8 | 6 | +1 day |
| South | 8 | 25 | 2 | 26 | +1 day |
| Overall | 10 | 21 | 10 | 10 | -11 days |

The overall average falls while the mean rises in every clinic. This is
an example of Simpson's paradox. North handles a larger share of visits in
2026, and its waits are shorter than South's in both years. This synthetic
example describes a pattern. It cannot establish why the pattern occurred.

## Syntax and interpretation

Insert one optional clause after the question and before the optional try line.

```ebnf
within = "within" name { "," name } [ "at" "least" integer "each" ]
```

- Use one or more unique columns separate from the group and numeric field.
  For example, `within clinic, priority` uses observed combinations, not two
  independent analyses. Labels are matched exactly. Missing labels in a
  selected group stop execution. Unobserved combinations are not inferred.
- The default is one observation on each side. The threshold is a positive
  count per side. It is neither a statistical significance test nor a
  privacy control. Raising it to three in the example makes both clinics
  ineligible. The overall answer still includes all selected rows.
- A full reversal requires complete coverage, a nonzero overall contrast,
  and the opposite strict direction in every observed cell. Ties never
  qualify. With incomplete coverage, holds_in_all is null and no mean
  breakdown is reported. Review counts before interpreting results.
- The optional try clause runs independently on each eligible cell and on
  the pooled data. These are separate hypothetical changes. Do not add
  the individual failure counts to estimate the pooled breakpoint.

## Exact reconciliation

For each cell, x and y denote its target and reference means. p and q
denote its fractions of the target and reference populations respectively.
Kivrenza computes the following symmetric contributions using rational arithmetic.

| Component | Contribution per cell |
|---|---|
| Within | (p + q) × (x − y) / 2 |
| Mix | (p − q) × (x + y) / 2 |
| Sum | p × x − q × y |

Summing the contributions reproduces the overall mean difference exactly.
The symmetric allocation averages the two possible orders of changing
rates and weights. It is a descriptive choice. Other allocations can
differ. Only means receive this breakdown. For medians and percentiles
Kivrenza instead recomputes each statistic directly from its own observations.

## Verify a saved result

    python kivrenza.py within.kvz --json > report.json
    python kivrenza.py within.kvz --verify report.json

Save the report as UTF-8. Verification recomputes the complete JSON,
including raw byte fingerprints. The within.evidence_sha256 digest binds
the question, thresholds, sorted labels and observed frequencies. Moving
a value between clinics can leave the overall distribution unchanged
while altering the within digest. A digest is not a digital signature.
Reports contain subgroup labels and counts, including small cells.

## Data interfaces

Python run_rows expects (group, value, dimension1, ...) tuples in clause
order. The registered SQLite aggregate takes arguments in that same order.
Use a fresh connection when changing programs with different arities.
R users can run kivrenza_run("within.kvz", data = read.csv("clinics.csv")).
The optional SQL and columnar adapters project the additional columns.
Those drivers require separate environment testing. Avoid identifiers
with nearly one distinct value per row. Memory depends on distinct
subgroup/value combinations and output size grows with the number of cells.
