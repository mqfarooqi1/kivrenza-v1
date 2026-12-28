# When is one measurement enough? (0.85)

If you know the price of each reading and how often reports occur, see
[cost-aware measurement order](CERTIFIED_COST.md).

Set a limit on [worst regret](CERTIFIED_REGRET.md). Kivrenza can decide
immediately, request a reading, or abstain. After a reading, it checks
whether one allocation meets the limit for every true state still
possible. If so, it stops. Otherwise it works out which readings of
the other input could settle the decision.

The planner can use several disjoint stopping ranges. It is not limited
to the single threshold in [adaptive decisions](CERTIFIED_ADAPTIVE.md).
The additional flexibility matters even when only one reading is needed.

## Try a decision with zero regret

Use the [two-choice family](adaptive.example.json), fresh output paths
and the independently approved digest of the sealed plan in place of HASH.

    python -m kvz_regions seal adaptive.example.json --out family.plan
    python -m kvz_regions solve family.plan --trust-sha256 HASH --out family.map
    python -m kvz_sequential family.plan family.map --trust-sha256 HASH --max-regret 0 --out sequence.proof
    python -m kvz_sequential_verify family.plan family.map sequence.proof --trust-sha256 HASH --max-regret 0

The checker asks for x. Repeat the last command with the report options
in the table, reusing the same proof.

| Report options | Next action |
| --- | --- |
| `--x 2/5` | Choose A immediately. |
| `--x 1/2` | Measure y. |
| `--x 1/2 --y 0` | Choose B. |
| `--x 1/2 --y 1` | Choose A. |
| `--x 8/15` | Choose B immediately. |

A is optimal throughout the hidden y range when x ≤ 2/5. B is optimal
throughout when x ≥ 8/15. Only the open interval (2/5, 8/15) requires
another measurement. With exact readings at x = 1/2, the decision
changes where y = 3/4. Both allocations tie there.

On the [25-variable example](regions.example.json), use a new plan,
map and proof with `--max-regret 5`. The planner selects y first.
It can stop throughout [0, 8/9]. If y is 9/10 it requests x and every
exact x in [0, 1] then suffices. Starting with x would cover [0, 3/4]
and the isolated reading 1. An isolated reading is valid even though
it contributes no length.

## What if a reading is inaccurate?

Repeat the two-choice example with `--x-error 1/100 1/100` on both
sequential commands. A reported x of 1/2 now leaves true x between
49/100 and 51/100. A second reading of y resolves the decision at or
below 27/40 or at or above 33/40. At y = 3/4, the checker abstains
because neither allocation guarantees zero regret over that entire range.

Error options use the [directional measurement model](CERTIFIED_MEASUREMENTS.md).
A report z with under-reading bound u and over-reading bound v restricts
the true input to [z − v, z + u] intersected with the approved box.
The two axes have independent bounds. For negative fractional reports,
use the form `--x=-1/10`.

## Interpret the output

Check `verified` and then `step.action` on every call.

- **decide** returns the allocation in `values` and a verified
  `worst_regret` over the current box. The checker minimises that
  shortfall and applies the existing allocation tie-break rules.
- **observe** names the next axis. After the first report,
  `remaining.stop` lists the second readings that will suffice.
  If all second readings would fail, the checker abstains immediately.
- **abstain** supplies a reason and no allocation. A verified proof
  can legitimately result in abstention.

The checker is stateless. Pass the first report again with the second.
The `used` field records only readings needed to decide. A valid extra
report cannot change an earlier decision. The checker validates the
range of every supplied report. Missing reports stay unknown.

The proof binds the family digest, map digest, target, box, error bounds
and first-axis preference. Use `--first x` or `--first y` when the order
is constrained. The default `auto` prefers an axis that always suffices,
then the largest fraction of the report interval where one reading
suffices, then x. An interval of zero length scores 1 if its sole point
suffices and 0 otherwise. For a positive length, inspect `complete`
as well as `coverage` because even a single unresolved point matters.
Coverage describes interval length. It is not a probability, an expected
saving or an estimate of sensor cost.

Both commands support `--lower X Y`, `--upper X Y`, `--x-error UNDER OVER`
and `--y-error UNDER OVER`. Repeat these settings when verifying.
Installed commands are `kivrenza-sequential` and `kivrenza-sequential-verify`.
Python callers can use `kvz_sequential.solve_sequential` and
`kvz_sequential_verify.verify_sequential` with plan and map bytes,
`trusted_sha256`, `max_regret` and optional `first`, `lower`, `upper`,
`x_error`, `y_error` and `cancel_event`. The checker takes proof bytes
first and accepts optional `x` and `y`. Use exact numeric strings.

## Why the ranges are checked

For each candidate the planner projects constraint violations and
excess regret onto the first axis. These projected intervals expand
by the measurement bounds. Their complement gives the reports where
that candidate is safe. The union across candidates gives every report
where some fixed choice works. Endpoint membership accounts for
strict constraints and open map cells.

The detached checker eliminates the hidden coordinate by combining
lower and upper bounds on it. This independent calculation uses exact
rational halfspaces and retains strictness. Both paths share interval
operations and the underlying verified map. The checker reconstructs
the entire first-stage proof before applying reports. It computes the
second stage on demand and checks the final allocation over the
compatible box. Approved work, time and proof-size limits apply.
A resource error provides no decision.

The [audit](sequential_audit.py) uses exhaustive allocation comparisons
on 27 synthetic models. It tests stopping boundaries and interior probes
on both axes, then checks conditional second readings. The
[results](sequential_audit_results.json) can be reproduced with
`python -B sequential_audit.py`. External validation remains open.
