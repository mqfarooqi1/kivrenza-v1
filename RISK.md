# How much change does 95% confidence require?

Select **Risk** in the playground or run `python kivrenza.py risk.kvz`.
The six [fictional sales](sales.csv) start with total profit of 3520.
For this example, assume that realised profit equals the calculated total
plus a normally distributed error with mean zero and standard deviation 800.

```kivrenza
take "sales.csv"
derive profit = revenue - cost

achieve profit >= 5000 {
    confidence 95%
    uncertainty 800
    adjust revenue
    adjust cost
    limit change to 20%
}

find safest solution
explain risks
visualise uncertainty
```

| Plan | Revenue | Cost | Expected profit | Chance of at least 5000 |
| --- | ---: | ---: | ---: | ---: |
| Original | unchanged | unchanged | 3520 | 3.22% |
| Smallest qualifying | +18.54% | -18.54% | 6315.88 | 95.00% |
| Safest | +20% | -20% | 6536 | 97.26% |
| Revenue only at cap | +20% | unchanged | 5380 | 68.26% |
| Cost only at cap | unchanged | -20% | 4676 | 34.27% |

Figures are rounded for display. Switch to `find smallest change` to see
the qualifying adjustments. Use the selector to compare expected totals,
one-sided bounds and failure probabilities. Try 99% confidence. The required
mean rises to 6861.08, beyond the best attainable 6536. The remaining
gap is 325.08. The program still returns the best available plan and marks
the goal infeasible.

## Model and limits

- Specify confidence and uncertainty together. Confidence is a one-sided
  success probability from 50% up to, but excluding, 100%. Uncertainty
  is a positive standard deviation in the units of the **whole total**.
  Kivrenza does not estimate it from the CSV. It stays fixed across plans.
- The goal applies to the sum of the last numeric derivation. The existing
  [linear goal restrictions](GOALS.md) and fixed row set apply. No
  row-level noise, changing variance or correlation is inferred.
- For a lower goal, add the standard normal quantile times the standard
  deviation to the target. At 95% the adjustment is about 1.64485 times
  800, or 1315.88. For an upper goal, subtract this adjustment.
- **find smallest change** minimises the largest absolute percentage
  adjustment that attains the required probability. If the original
  qualifies, no adjustment is needed.
- **find safest solution** maximises the success probability. With fixed
  uncertainty this takes every input with nonzero effect to its most
  favourable allowed limit, even if the original already qualifies.
  This objective does not penalise adjustment costs.
- After find, optionally request explain risks and then visualise
  uncertainty. Omit both probability settings to retain deterministic
  goal syntax. Probability calculations use numerical normal quantiles
  and tail probabilities. Displayed percentages may round to zero or 100.

The results describe the supplied model. Changing the uncertainty or
assuming a different distribution can change whether a target qualifies.

## Reproduce a result

In a UTF-8 shell run

```sh
python kivrenza.py risk.kvz --json > risk.json
python kivrenza.py risk.kvz --verify risk.json
```

Inspect pipeline.goal.status for feasibility and pipeline.goal.risk
for the original, chosen and best profiles. The minimum profile appears
only if the requested confidence is attainable. Each profile reports the
mean, success probability, failure probability and one-sided bound.
Verification checks the calculation and inputs. It cannot validate the
uncertainty assumption against future observations.
