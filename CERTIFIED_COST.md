# Which measurement should come first? (0.86)

A cheap reading can be expensive overall if it almost always leads to
another one. Kivrenza compares both orders using a price for each
reading and the observed frequencies of paired reports. It minimises
the largest **mean measurement cost per case** across the workload
profiles you supply.

Every route uses the same [sequential stopping rule](CERTIFIED_SEQUENTIAL.md)
and the same worst-regret limit. Prices and counts choose the order.
They cannot change which true states are feasible or relax that limit.
If neither order can settle a case, the checker abstains.

Once you have a plan, [audit new paired readings](CERTIFIED_SHIFT.md)
to see when the order may need review.

## Example with a morning and evening profile

The [decision model](cost.example.json) has two allocations. Either
reading at or below 1/2 allows a zero-regret decision immediately.
A larger first reading requires the other measurement. In the
[workload](workload.example.json), x costs 3 units and y costs 2.
Each profile has ten cases.

| Order | Morning mean | Evening mean | Larger mean |
| --- | ---: | ---: | ---: |
| Always measure both | 5 | 5 | 5 |
| x first | 3.2 | 4.8 | 4.8 |
| y first | 4.7 | 2.3 | 4.7 |
| x first with probability 3/5 | 3.8 | 3.8 | 3.8 |

In the morning, x alone settles nine cases. The ten first readings cost
30 units and the one additional y costs 2, giving 32/10. In the evening
only one x reading suffices. The nine extra y readings bring the total
to 48/10.

The best single order starts with y. Optional mixed routing reduces the
larger expected mean by 0.9 units, about 19.1%. This is a synthetic
expectation. Individual cases can still cost 5 units, and actual batch
averages can vary.

## Run and verify

Choose unused output paths. Replace HASH with the independently approved
digest of the sealed family. Review the workload before using it.

    python -m kvz_regions seal cost.example.json --out family.plan
    python -m kvz_regions solve family.plan --trust-sha256 HASH --out family.map
    python -m kvz_cost family.plan family.map workload.example.json --trust-sha256 HASH --max-regret 0 --out single.proof
    python -m kvz_cost_verify family.plan family.map workload.example.json single.proof --trust-sha256 HASH --max-regret 0

The checker asks for y. Append `--y 1` to see a charge of 2 so far
and a request for x costing 3. Append `--y 1 --x 1/4` to see the final
decision and a total of 5. With `--y 1/4`, it stops after spending 2.

For a mixed plan, supply the mode to both commands.

    python -m kvz_cost family.plan family.map workload.example.json --trust-sha256 HASH --max-regret 0 --mode mixed --out mix.proof
    python -m kvz_cost_verify family.plan family.map workload.example.json mix.proof --trust-sha256 HASH --max-regret 0 --mode mixed

With an interior mixture the next action is `route`. Add `--draw` to the
verification command before taking any readings. Record the returned
ticket and replace `--draw` with `--ticket N` on every subsequent call
for that case. Include previous readings each time. The checker is
stateless. A plan with a single optimal order needs no ticket.

For a reproducible demonstration, tickets 0, 1 and 2 start with x.
Tickets 3 and 4 start with y. For live use, draw a fresh independent
uniform ticket for each case. Selecting tickets after seeing the data,
redrawing or correlating them with the workload invalidates the expected
cost calculation. It does not alter the per-decision regret checks.

## Prepare a workload

The JSON schema name is `kivrenza.measurement-workload/1`. Use
nonnegative exact strings for prices and exact strings for both report
coordinates. Negative reports are allowed where sensor bounds permit them. Counts are positive JSON integers, at most 2^63 − 1.
The following example represents eight historical cases.

```json
{
  "schema": "kivrenza.measurement-workload/1",
  "costs": {"x": "3", "y": "2"},
  "profiles": {
    "morning": [
      {"x": "1/4", "y": "1", "count": 7},
      {"x": "1", "y": "1/4", "count": 1}
    ]
  }
}
```

Use paired reports representative of the cases you expect. Records with
missing second readings after an early stop do not supply the frequencies
needed to evaluate the opposite order. Repeated pairs are aggregated.
Each profile is normalised separately. The planner chooses one rule for
all profiles before learning the case's profile. It does not assume the
profile totals predict their relative frequency.

The proof binds the exact workload bytes, map, approved family, target,
mode, measurement errors and domain. Reformatting the workload requires a
new proof. Supply `--lower`, `--upper`, `--x-error` and `--y-error` as
in the [sequential guide](CERTIFIED_SEQUENTIAL.md). Repeat these settings
for verification. Reports outside the historical sample remain eligible
when inside the approved domain.

## Read the bill and proof

- `step.spent` accounts for the readings actually needed on this path.
  A useless second reading is skipped, including on an early abstention.
  A fixed decision needs no measurement. No money is transferred.
- `result.profiles` reports each order's reading counts, early decisions,
  total decisions, abstentions and mean cost. Mean cost includes cases
  ending in abstention. No penalty for abstention is assumed.
- `worst_mean_cost` and `worst_profiles` identify the most expensive
  expected workload. `improvement` compares the selected plan with the
  best single order. All costs use the supplied units.
- The default mode is `single`. Ties prefer y. In `mixed` mode the
  smallest optimal probability of starting with x wins a tie.

For each profile, expected cost is a line in the probability of choosing
x first. The solver constructs the upper envelope of those lines. The
detached checker recomputes frequencies using the sequential verifier's
constraint elimination and checks the active slopes at the proposed
minimum. It imports no order search code. Both paths share the billing
rules. The [audit](cost_audit.py) compares the solution with all pairwise
line intersections and separately replays individual decisions through
the earlier checker. Run `python -B cost_audit.py` to reproduce the
[results](cost_audit_results.json).

Installed commands are `kivrenza-cost` and `kivrenza-cost-verify`.
Python functions `kvz_cost.solve_cost` and `kvz_cost_verify.verify_cost`
accept plan, map and workload bytes, `trusted_sha256`, `max_regret`
and optional `mode`, `lower`, `upper`, `x_error`, `y_error` and
`cancel_event`. The checker takes proof bytes first and accepts
`draw`, `ticket`, `x` and `y`.

The model assumes fixed additive measurement costs and at most two
readings. Performance guarantees on cost depend on the supplied
frequencies. They do not cover arbitrary future shifts. Larger workloads
with many distinct uncertain reports can reach the model's work, time
or proof-size limits. External validation remains open.
