# Which input should I observe before choosing? (0.82)

For measurement errors, intervals and unavailable readings, see
[decisions with uncertain readings](CERTIFIED_MEASUREMENTS.md).

Suppose two inputs vary and you can measure only one. You can prepare
two allocations in advance and switch between them at one threshold.
Kivrenza finds the best such rule and compares it with committing now.

The score is [worst regret](CERTIFIED_REGRET.md). At each input pair,
compare the lowest scenario margin of your allocation with the highest
such margin achievable if both inputs were known. Minimise the supremum
of that gap over the requested box. Every allocation must satisfy all
constraints wherever its rule selects it.

## A threshold inside a map region

The [worked model](adaptive.example.json) has two choices. A adds 2 to
the normal margin, B adds 2 to the stress margin. Before those additions,
the normal margin is 3x and the stress margin is 2 - 2x + 2y/3.

| Information available | Rule | Worst regret |
| --- | --- | ---: |
| Neither input | Always choose B | 2 |
| Only y | No improvement over a fixed choice | 2 |
| Only x | A for x ≤ 7/15, B otherwise | 1/3 |

At x = 7/15, the hidden extremes y = 0 and y = 1 favour opposite choices.
Whichever allocation you choose there, one extreme costs 1/3. To the left,
A's regret cannot get worse. To the right, B's cannot get worse. This
proves both the lower bound and the rule that achieves it. The switch
is inside an interval between projected map vertices. Searching just
those vertices would miss it.

## Run, check and apply

Use unused output paths in the repository root. Replace HASH with the
independently approved digest of the sealed family.

    python -m kvz_regions seal adaptive.example.json --out family.plan
    python -m kvz_regions solve family.plan --trust-sha256 HASH --out family.map
    python -m kvz_adaptive family.plan family.map --trust-sha256 HASH --out rule.proof
    python -m kvz_adaptive_verify family.plan family.map rule.proof --trust-sha256 HASH --observe 7/15

The final command verifies the entire rule before returning A. With
`--observe 3/4` it returns B. Omit that option to inspect the proof
without making a decision. The installed commands are `kivrenza-adaptive`
and `kivrenza-adaptive-verify`.

Both policy commands accept `--axis auto` (default), `--axis x` or
`--axis y`. Choose a specific axis if only that measurement is possible.
Restrict the box with, for example, `--lower 1/4 1/4 --upper 3/4 3/4`.
The bounds are inclusive, and a coordinate may be fixed. Repeat the same
query at verification. Observations must lie in the selected axis range.

## Interpret the result

- **adaptive** recommends the input in `observe`. Use the corresponding
  entry in `alternatives`. Below the threshold take `left`, above it
  take `right`. At equality use `equal_to`. A branch can consist of
  a single endpoint when a constraint is strict.
- **fixed** recommends the allocation in `fixed.values`. Observation
  cannot improve the guarantee, so the checker needs no observation.
- **no_policy** means that no rule of the requested kind works across
  the box. Even if every point admits some allocation, a single measured
  input may be insufficient.
- A null alternative means the axis cannot support a feasible policy.
  If no single choice works throughout the box,
  `fixed` is null. An adaptive rule may still work. In that case
  `improvement` is null because there is no finite baseline to subtract.

A fixed choice wins ties with observing an input. Equal adaptive scores
prefer x. At a given threshold, tied assignments of equality prefer the
left branch. Each branch breaks allocation ties by weighted effects,
then lower cost, then lexicographically smaller quantities.

## Why the certificate works

The solver validates the [map](CERTIFIED_REGIONS.md) and uses all its
nondominated candidates. As a cut moves right, the best possible regret
on the left cannot decrease. The right side has the reverse property.
The solver brackets the crossing using projected vertices and feasibility
changes. Inside the remaining interval, each moving edge intersection
is affine in the cut. The solver intersects the resulting upper envelopes
using exact fractions. It tests both ways of routing the boundary.

The detached checker imports no threshold search code. It recomputes
the best allocations for each side of the proposed cut, including and
excluding the boundary. For any cut further right, the left side must
cover the current closed prefix and approach all cells immediately to
its right. The checker takes a lower bound over all such extensions.
It does the symmetric check for cuts further left. These two bounds
exclude every better threshold, including improvements through a jump
at a strict constraint. The proof binds the family, map, box and allowed
axes. Different optimal cuts can have valid certificates.

## Evidence and limits

Run `python -B adaptive_audit.py` to reproduce the [audit](adaptive_audit_results.json).
It checks 24 families with known optimal rules. Another 27 synthetic
models use exhaustive fixed baselines and 820 pointwise checks of returned
rules. Those point checks are a separate diagnostic. The continuous
guarantee comes from the certificate. The larger [25-variable model](regions.example.json)
chooses x at 1/2 with regret 6. Observing y gives 20/3 and committing
in advance gives 10.

The Python API and CLI assume one exact observation, one threshold
and no observation cost. They do not handle measurement error or
estimate expected savings. The search can compare many candidate pairs.
Approved time, work and proof-size limits apply. An interrupted search
gives no guarantee. All examples are synthetic.
