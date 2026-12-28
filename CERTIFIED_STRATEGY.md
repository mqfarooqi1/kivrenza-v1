# Should we replace the current measurement strategy? (0.88)

For binding workloads and a replayable proof of the smallest holdout
reversal, see [strategy explanations](CERTIFIED_STRATEGY_EXPLANATION.md).

A [workload warning](CERTIFIED_SHIFT.md) can point to a cheaper order.
Switching every case to that order may penalise people who still have
the old workload. Kivrenza finds the best change allowed by your cost
limits, then tests it on a fixed number of later cases. The final
decision stays with the reviewer.

## Worked example

The [original plan](CERTIFIED_COST.md) starts with x on three of five
tickets. Recent observations favour starting with y. Suppose each
existing workload can absorb at most 0.30 extra units per case.

| Expected cost per case | Current, 60% x | Always y | Proposed, 40% x |
| --- | ---: | ---: | ---: |
| Morning | 3.80 | 4.70 | 4.10 |
| Evening | 3.80 | 2.30 | 3.30 |
| 100 new synthetic cases | 3.80 | 2.15 | 3.25 |

Always starting with y would raise the morning bill by 0.90. Reducing
the x share to 40% uses exactly the permitted 0.30. On the later
sample the proposed plan saves 0.55 units per case. That is about
14.5% of the original expected cost. These are modelled measurement
bills. They exclude the cost of collecting paired audit readings.

## 1. Fix the proposal

Follow the [shift example](CERTIFIED_SHIFT.md) through verification.
Keep its plan, map, cost proof, original log and shift proof. Use
the same trusted plan digest in place of HASH below. Run from the
checkout with new output paths.

The [guard](guard.example.json) supplies one nonnegative allowance
per named profile, a positive number of later observations, a
nonnegative minimum saving and a risk between zero and one.

```json
{
  "schema": "kivrenza.strategy-guard/1",
  "caps": {"morning": "3/10", "evening": "3/10"},
  "horizon": 100,
  "margin": "1/10",
  "risk": "1/20"
}
```

    python -m kvz_strategy family.plan family.map workload.example.json cost.proof shift.example.json shift.proof guard.example.json --trust-sha256 HASH --max-regret 0 --mode mixed --out proposal.proof
    python -m kvz_strategy_verify family.plan family.map workload.example.json cost.proof shift.example.json shift.proof guard.example.json proposal.proof --trust-sha256 HASH --max-regret 0 --mode mixed

Keep the same bounds, error limits, regret, mode, shift alpha and
shift minimum saving throughout. The guard's margin and risk apply
separately to the later trial. Installed commands are
`kivrenza-strategy` and `kivrenza-strategy-verify`.

A proposal requires a savings alert in the direction favoured by
the entire training log. If there is no such signal, the means tie
or the caps block all improvement, the result is `keep_current`.
Otherwise `collect_holdout` invites a trial. **Record the verified
proposal's certificate_sha256 in a trusted place before viewing
any later outcomes.** Use that recorded value for PIN.

## 2. Evaluate once

The [extended log](holdout.example.json) contains the original 270
cases followed by exactly 100 new pairs. In a real trial, collect
a fresh representative sample independently of training. Observe
both readings even if one would settle the decision. Recording one
reading must not affect the other.

    python -m kvz_strategy family.plan family.map workload.example.json cost.proof holdout.example.json shift.proof guard.example.json --trust-sha256 HASH --max-regret 0 --mode mixed --proposal proposal.proof --trust-proposal-sha256 PIN --out evaluation.proof
    python -m kvz_strategy_verify family.plan family.map workload.example.json cost.proof holdout.example.json shift.proof guard.example.json evaluation.proof --trust-sha256 HASH --max-regret 0 --mode mixed --proposal proposal.proof --trust-proposal-sha256 PIN

The checker replays the original shift proof against the chronological
prefix, verifies the pinned proposal and scores only the remaining
cases. A run crossing the boundary is split at the exact case count.
A different prefix, guard, proposal or sample size fails verification.
The horizon and replay must fit the model's resource budget.

| Outcome | Meaning |
| --- | --- |
| `keep_current` with `margin_not_met` | Average savings did not exceed the required margin. |
| `keep_current` with `insufficient_evidence` | Savings exceeded the margin but the sample gave too little evidence. |
| `request_approval` | Both checks passed. Review sampling and operational costs before authorising any change. |

Neither command deploys a strategy. A verified certificate establishes
what follows from the supplied inputs. It cannot prove the date of
collection, independence, completeness or authenticity of those inputs.

## What the checker verifies

Let p be the probability of starting with x and p₀ the current share.
For each profile let m be its x-first mean bill minus its y-first
mean bill. Its change in expected cost is (p − p₀)m. The optimiser
intersects the constraints (p − p₀)m ≤ cap with [0,1] and moves
to the endpoint favoured by training. In single mode only 0 and 1
are available. The verifier checks feasibility and proves that a
further improvement would cross a binding cap or leave the allowed
set. The decision map and its stopping and abstention rules stay fixed.
Caps protect the supplied profile means. Individual bills and new
populations can behave differently.

For each fresh pair compute the difference between the current and
proposed expected bills over possible tickets. Call the mean difference
D and the required margin M. A bound on the width of a single paired
difference is W = |p − p₀| times the sum of both prices. Each order
can cost at most its first price more than the opposite order, since
both routes either skip measurement or pay for their first reading.

Let k be the smallest positive integer with 2^(-k) ≤ risk. Require
D > M and 2n(D − M)² ≥ kW². Under independent identically distributed
fresh cases with true mean saving at most M, Hoeffding's inequality
bounds the probability of passing by exp(−k) ≤ risk. The calculation
uses exact fractions and a conservative integer threshold. The bound
covers one frozen proposal at one fixed sample size. Reusing the
holdout to tune proposals or repeatedly trying new samples until one
passes invalidates that interpretation.

## Reproduce the audit

    python -B -m unittest -v test_strategy test_shift test_cost
    python -B strategy_audit.py

The [saved results](strategy_audit_results.json) include 2,940 small
optimisation cases checked by enumerating all relevant shares. For
the example's two outcomes, a favourable case saves 0.60 and an
unfavourable one costs an extra 0.40. Across all 101 possible counts
out of 100 cases, the test first passes at 66 favourable cases. At
65 it retains the current plan. These synthetic checks make no claim
about performance on a production workload.
