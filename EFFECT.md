# Kivrenza 0.7 | When the mix of cases changes the answer

Run `python kivrenza.py effect.kvz` or append `--json` to inspect exact
fractions and counts. All 20 deliveries in [routing.csv](routing.csv)
are synthetic. Each row represents a single delivery.

```kivrenza
use "routing.csv"
effect on_time {
    outcome delivered
    exposure new_route
    adjust by difficulty
    standardize to sample
    challenge mix
}
```

## Read the result

The outcome denotes on-time delivery. The exposure is 1 for the new
route and 0 for the old route. All contrasts subtract old from new.

| Difficulty | Old route | New route | Difference | Sample share | Share at tie |
|---|---:|---:|---:|---:|---:|
| Easy | 4/8 | 2/2 | +50 pp | 1/2 | 1/3 |
| Hard | 1/2 | 2/8 | -25 pp | 1/2 | 2/3 |

The new route handles eight hard cases out of ten. The old route handles
only two. Overall, 40% of new-route and 50% of old-route deliveries were
on time. That gives a crude difference of -10 percentage points (pp).

Giving each route the pooled 50/50 mix yields 62.5% versus 50%, a
difference of +12.5 pp. Moving one sixth of the target mass from easy
to hard gives a tie. These are hypothetical weights, not edits to rows.
With only two observations in the smallest arms, sampling error could
be substantial. No confidence interval is calculated.

## Specification

```ebnf
effect = "use" quoted "effect" name "{"
         "outcome" name "exposure" name
         "adjust" "by" name { "," name }
         "standardize" "to" "sample" "challenge" "mix" "}"
```

This standalone form uses the [CSV lexical rules](SPEC.md). Use unique
headers and distinct column names. Outcome and exposure must each be
literal 0 or 1 after trimming whitespace. Adjustment columns are
categorical. Labels match exactly and joint strata use the full tuple.
Missing selected fields and malformed rows stop execution. Binning,
covariate selection and missing-data assumptions are the analyst's
responsibility. Avoid high-cardinality adjustments that fragment the data.

For each stratum i let w_i be its fraction of all rows, and d_i the
observed rate under exposure 1 minus the rate under exposure 0. The
standardized contrast is the sum of w_i times d_i. The two standardized
rates are reported separately. Reversal means strictly opposite signs.
A zero on either side does not count as a reversal.

### Overlap and missing cells

Report the minimum arm count across all observed strata. If a stratum
lacks either exposure level, suppress the point estimate and mix search.
For the lower bound set absent exposed rates to 0 and absent unexposed
rates to 1. Reverse these assignments for the upper bound. Keep all
observed rates and pooled weights fixed. These are missing-cell bounds,
not statistical confidence limits. Without any observations in one arm
the crude comparison is also unavailable.

### Exact mix sensitivity

Find weights q summing to one with q_i >= 0 and sum(q_i d_i) = 0.
Minimise total variation, half the sum of absolute weight changes.
Only observed strata are eligible. Rates within each stratum stay fixed.
For a negative contrast negate all differences first. Move mass from
the largest differences into the smallest until the gap closes. Each
unit moved benefits most at that destination. Exhausting higher-gain
sources first minimises the required mass by exchange. The destination
can accept all other mass. If all differences are strictly the same
sign, a tie is impossible. A zero estimate already ties at distance 0.

The algorithm uses exact fractions, sorts k strata in O(k log k) time
after counting rows and checks the resulting weights and contrast.
JSON reports mix_distance and per-stratum tie_weight when feasible.
The three-stratum regression test independently searches the endpoints
and bends of the distance function along the feasible tie line.

## Interpretation and interfaces

This calculation describes associations. Causal interpretation requires
well-defined interventions, consistency, conditional exchangeability,
adequate overlap and a defensible adjustment set. Observed cell counts
alone cannot validate these assumptions. The mix challenge does not
quantify unmeasured confounding. See Hernan and Robins,
[Causal Inference: What If](https://www.hsph.harvard.edu/miguel-hernan/wp-content/uploads/sites/1268/2024/01/hernanrobins_WhatIf_2jan24.pdf),
chapters 3 and 13, for standardization and identification.

Use the CLI, Python `kivrenza.run("effect.kvz")`, Python run_text with a CSV
base directory or base R `kivrenza_run("effect.kvz")`. The two-column
run_rows and SQLite claim aggregate remain specific to claim programs.
Reports include hashes of the raw program and CSV. Review group labels
and cell counts before sharing.
