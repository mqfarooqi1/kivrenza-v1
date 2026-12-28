# When should we reconsider a measurement order? (0.87)

In the [cost example](CERTIFIED_COST.md), a plan takes x first on
three out of five tickets. Its expected bill is 3.8 units per case in
both the morning and evening. Now suppose that almost every case can
be settled by measuring y alone. **The expected bill is still 3.8.**
A dashboard tracking only that bill would miss the opportunity to
spend 2 units instead.

Kivrenza replays each audited pair in both orders under the original
stopping rule. It compares their costs with the plan's expected cost
over its tickets. Every comparison uses the original regret target,
measurement errors, prices and decision map. No warning changes a plan.

## Try the example

Run these commands from the repository root with fresh output paths.
Inspect the model and verify its sealed plan independently. Replace
HASH throughout with the SHA-256 digest of the plan you trust.

    python -m kvz_regions seal cost.example.json --out family.plan
    python -m kvz_regions solve family.plan --trust-sha256 HASH --out family.map
    python -m kvz_cost family.plan family.map workload.example.json --trust-sha256 HASH --max-regret 0 --mode mixed --out cost.proof
    python -m kvz_shift family.plan family.map workload.example.json cost.proof shift.example.json --trust-sha256 HASH --max-regret 0 --mode mixed --out shift.proof
    python -m kvz_shift_verify family.plan family.map workload.example.json cost.proof shift.example.json shift.proof --trust-sha256 HASH --max-regret 0 --mode mixed

Installed commands are `kivrenza-shift` and `kivrenza-shift-verify`.
Use the same options for both. Match the cost plan's mode (default
`single`), bounds, error limits and regret target. Set the alert risk
with `--alpha 1/20` and the minimum savings in cost units per case with
`--min-saving 0`. Choose both before collecting the audit sample.

The [sample log](shift.example.json) begins with 30 balanced cases.
The next 240 pairs all favour y. At case 130 the monitor flags more
second readings after x and fewer after y. At case 190 it flags the
saving from starting with y. The output lists the first crossing of
each threshold and the means over the **whole** log.

| Action | Interpretation |
| --- | --- |
| `monitor` | No signal has crossed its threshold. Small or brief changes can go undetected. |
| `investigate` | A frequency or cost signal crossed. Check the data and operating conditions. |
| `review_order` | At least one alternative crossed its savings threshold. Check the listed orders on fresh cases before acting. |

Crossings remain visible after a reversal. Both orders can appear if
they were advantageous at different times. The first crossing is the
time evidence was sufficient. The underlying change may have begun
much earlier.

After a savings alert, [propose and evaluate a replacement](CERTIFIED_STRATEGY.md)
using a cost cap for each original profile and a separate audit sample.

## Collecting a valid log

Use a representative audit sample with **both readings for every
selected case**, even when the first reading would have sufficed.
Selecting only cases where routine operations requested a second
reading biases the comparison. Measuring one input must not change
the other. The audit itself can cost extra. Modelled bills include
only the measurements each policy would request.

```json
{"schema":"kivrenza.measurement-log/1","runs":[
  {"x":"1/4","y":"1","count":5},
  {"x":"1","y":"1/4","count":5}
]}
```

Keep chronological order. Each positive integer count repeats a pair
consecutively. Exact reading strings must be within the report domain.
Expanded counts consume the model's node budget, including 11 units
per observation. A long log may require a larger approved budget.

For an extension, give both commands the full longer log and
`--previous shift.proof`. Write the new proof to a fresh path. The
checker replays the old certificate against a strictly shorter prefix
under the same settings, including when the prefix ends inside a run.
Equivalent fractions and adjoining identical runs have the same
meaning. Look for `prefix_checked` in the verifier's output. Without
that option there is no comparison to a prior log. Retain a trusted
copy of the prior certificate. Content hashes alone cannot authenticate
observations or detect omissions in the original source.

## What the risk setting means

Freeze the reference profiles and settings before monitoring. For each
profile compute the mean of each observable. Test both the high and
low sides of four frequencies (second reading after x, second reading
after y, second reading in both orders, abstention). Test the high
side of the plan's expected bill and of the savings for each order.
Savings equal the plan's expected bill minus that order's bill.
High limits use the largest profile mean and low limits the smallest.
Each savings limit also has a floor of `min_saving`.

For a high signal the null assumption is that, given the entire past,
the conditional mean of the next value is at most its limit L. Reverse
the inequality for a low signal. This allows dependence subject to
those bounds. An estimated reference mean need not satisfy this
assumption. The test does not account for training sample uncertainty.

For observation z use a factor g = 1 + d(z − L)/W, with d equal to
+1 for high and −1 for low. W is 1 for frequencies and the sum of
prices for costs. For savings use the larger of that sum and the
alternative first price plus L. A zero width becomes 1. These choices
keep g nonnegative. Under the null its conditional expectation is at
most one.

At observation t, starting at 1, put weight 1/(t(t+1)) into a new
account so that late changes can accumulate evidence. Multiply all
active accounts by g. Equivalently, start with active balance A = 0
and apply the following update.

    A = floor(10^12 × (A + 1/(t(t+1))) × g) / 10^12
    evidence = A + 1/(t+1)

The last term reserves the weight of all future starts. Total evidence
starts at 1 and is a nonnegative supermartingale under the null.
Rounding down can only reduce it. By Ville's inequality the chance
of ever crossing 11/alpha is at most alpha/11 for each true null.
A union bound across the 11 signals gives an overall bound of alpha
for false warnings on this fixed stream. The default threshold is 220.
Restarting after inspecting the data, tuning settings on the same log
or testing many plans separately loses this combined guarantee.

## Reproduce the checks

The producer uses scaled integer arithmetic. The verifier independently
recomputes crossings with rational arithmetic and shares the validated
measurement and cost semantics. It also checks the supplied cost proof.

    python -B -m unittest -v test_shift test_cost
    python -B shift_audit.py

Compare with the [saved audit](shift_audit_results.json). The finite
check enumerates 4,096 sequences of 12 independent binary observations
with success probability 1/4. For one upper signal with limit 1/4,
13 sequences cross. Their combined probability is 37/16777216.
This illustrates one short experiment. The seven workload examples
are synthetic and do not estimate accuracy on real deployments.
