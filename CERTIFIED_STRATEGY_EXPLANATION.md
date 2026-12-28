# What would reverse a strategy recommendation? (0.89)

`kivrenza strategy explain` reports the protected workloads that limit a
repair. Given a completed holdout, it also finds the smallest number of
paired outcomes that could change the recommendation. A separate checker
replays both claims using the original certificates.

## Worked example

Follow the [strategy walkthrough](CERTIFIED_STRATEGY.md) to produce the
verified proposal and holdout evaluation. Use the same trusted plan digest
for `HASH` and the proposal digest recorded before the holdout for `PIN`.
The output path must be new.

```text
kivrenza strategy explain family.plan family.map workload.example.json cost.proof holdout.example.json shift.proof guard.example.json --trust-sha256 HASH --max-regret 0 --mode mixed --proposal proposal.proof --trust-proposal-sha256 PIN --evaluation evaluation.proof --out explanation.proof
kivrenza strategy verify-explanation family.plan family.map workload.example.json cost.proof holdout.example.json shift.proof guard.example.json explanation.proof --trust-sha256 HASH --max-regret 0 --mode mixed --proposal proposal.proof --trust-proposal-sha256 PIN --evaluation evaluation.proof
```

Use `shift.example.json` in place of `holdout.example.json` and omit
`--evaluation` and `--trust-proposal-sha256` to explain a proposal before
collecting later observations. The modules `kvz_strategy_explain` and
`kvz_strategy_explain_verify` can also be run with `python -m`.

The `repair` section shows that the morning workload limits the reduction in
x-first cases from 60% to 40%. Morning reaches its 0.30 cost cap at 40%.
Switching all cases to y-first would increase its mean bill by 0.90. A mixed
proposal reports every cap that ties at the limit in the preferred direction.
In single mode the report lists every workload that would exceed its cap
under the preferred switch. An endpoint or lack of a directional signal is
reported separately.

The original 100-case holdout requests approval and saves 0.55 per case.
The proof replaces the first 30 holdout pairs from `(1, 1/4)` to `(1/4, 1)`.
The mean saving becomes 0.25 and the result becomes `keep_current`. The lowest
possible saving after at most 29 replacements is 0.26, which still requests
approval. Starting from a `keep_current` evaluation with 65 favourable
cases, replacing one unfavourable pair with a favourable one moves the
evaluation to approval.

## What the proof checks

One change replaces both readings for one existing holdout case. The case
count, training prefix, measurement prices, cost caps, proposal and trial
rule are fixed. A replacement may use any paired report within the approved
reading bounds and may be reused across cases. `edits` gives one-based
holdout positions and counts, with `from` identifying the original pair.
All listed edits use the reported `replacement.pair`. If even replacing all
cases in the required direction cannot cross the trial threshold, the proof
reports `unreachable` and includes the best saving possible for that budget.

For a fixed strategy, the trial decision moves only one way as mean saving
increases. The proof uses the pair with the most helpful saving for the
opposite recommendation, ranks the original cases by the effect of that
replacement and adds the greatest effects first. The checker replays the
listed changes and separately bounds everything achievable with one fewer
change. Ties in impact are resolved by holdout position when generating a
proof.

The pure-order bill is determined by the first price and whether the first
report triggers a second measurement. If the observed pairs already attain
the price bound, that pair certifies the extreme. Otherwise the checker
examines exact reading intervals and boundaries. For each candidate, sensor
errors expand its violation polygons into report space. Between vertices
and crossings, their boundary order stays fixed on slices; checking each
boundary and one point per open interval covers all second-reading outcomes.
The checker then prices a concrete pair with the extremal status for each
axis. Replay uses the existing work, deadline and certificate limits.

The proof is a sensitivity statement about the recorded holdout. The
original evaluation remains the result used for reviewer approval.

```text
python -B -m unittest -v test_strategy_explain test_strategy
```
