# Decisions with uncertain readings (0.83)

If you already know the maximum acceptable shortfall, use
[automatic precision discovery](CERTIFIED_PRECISION.md) to find the allowable error.

A sensor reading of 0.45 may be consistent with several true values.
Which allocation still works across those possibilities? Should you
measure a different input instead?

Kivrenza extends [adaptive policies](CERTIFIED_ADAPTIVE.md) with a
separate error bound in each direction for each input. For a true
value z, any report from z − UNDER through z + OVER is possible.
Bounds are in input units. The true domain remains the requested box.
Reports can extend beyond it. No probability distribution is assumed.

## Reproduce a change of measurement

Use the [25-variable model](regions.example.json). Seal the plan in a
fresh output location and substitute its independently approved digest
for HASH throughout.

    python -m kvz_regions seal regions.example.json --out family.plan
    python -m kvz_regions solve family.plan --trust-sha256 HASH --out family.map
    python -m kvz_adaptive family.plan family.map --trust-sha256 HASH --x-error 1/10 1/10 --out rule.proof
    python -m kvz_adaptive_verify family.plan family.map rule.proof --trust-sha256 HASH --x-error 1/10 1/10

| Measurement | Worst regret with exact readings | Worst regret with x error ±0.1 |
| --- | ---: | ---: |
| None | 10 | 10 |
| x | 6 | 77/10 |
| y | 20/3 | 20/3 |

When x is accurate it gives the strongest guarantee. Once x can be
wrong by 0.1, y is preferable. Its threshold is 2/3. The score measures
the worst shortfall in minimum scenario margin against the best choice
with full information. It does not estimate average savings.

## Try partial and missing readings

For the smaller [two-choice example](adaptive.example.json), suppose x
can read up to 1/10 too low and 1/20 too high. Use the approved digest
of this second plan for SMALL_HASH.

    python -m kvz_regions seal adaptive.example.json --out small.plan
    python -m kvz_regions solve small.plan --trust-sha256 SMALL_HASH --out small.map
    python -m kvz_adaptive small.plan small.map --trust-sha256 SMALL_HASH --x-error 1/10 1/20 --out small.proof
    python -m kvz_adaptive_verify small.plan small.map small.proof --trust-sha256 SMALL_HASH --x-error 1/10 1/20 --interval x 2/5 1/2

Use one of the following options on the last command. Omit all three to
verify the policy without requesting a decision.

| Option | Meaning | Result in this example |
| --- | --- | --- |
| `--observe 53/120` | Apply the rule to a single report on the recommended axis | A at equality, policy worst regret 17/24 |
| `--interval x 2/5 1/2` | Choose once over all true states consistent with that range of reports | B for true x in [7/20, 3/5], worst regret 11/12 |
| `--missing` | Use the full box with no observation | Fixed fallback B, worst regret 2 |

An interval [a, b] gives the true range [a − OVER, b + UNDER] intersected
with the approved input range. Both report endpoints must be possible.
The checker recomputes the best fixed allocation for this narrower box.
It may select an allocation outside the original pair. A single report
uses the committed threshold rule instead. Use `--observe=-1/10` for a
negative fractional reading.

A missing reading calls for a fixed allocation that works throughout
the original box. If no single feasible allocation covers the relevant
box, the interval and missing modes return `abstain` without quantities.
An interval can still support a decision when a full-domain policy is
impossible. The guarantee for partial or missing information is separate
from the guarantee for a single report.

## How the guarantee works

At a measured threshold t, a true value up to t + UNDER can route left.
A true value from t − OVER onwards can route right. Within the overlap,
both allocations must work wherever their respective reports are possible.
The equality rule determines which outer endpoint is included.

The solver shifts each geometric and feasibility breakpoint into report
coordinates for each branch. Between those breakpoints it adjusts the
intercepts of the affine loss functions and solves the crossing exactly.
The detached checker reconstructs the two true ranges from the caller's
error bounds. It checks feasibility, worst regret and whether any lower
or higher measured threshold could do better.

Use `--axis x` or `--axis y` to restrict the permitted observation.
Repeat the axis, box and error settings at verification. The Python
functions `solve_policy` and `verify_policy` take `x_error` and `y_error`
as pairs of exact numeric strings. The checker also accepts
`observation="0.45"`, `interval=("x","2/5","1/2")` or `missing=True`.
Nonzero errors use the version 2 proof format. With zero errors the
version 1 format remains unchanged.

## Evidence and limits

Run `python -B measurement_audit.py` to reproduce the [audit](measurement_audit_results.json).
It compares 36 analytic solutions and 54 interval decisions with known
or exhaustively calculated answers. Another 2,789 sampled reports check
allocation feasibility and regret. Sampling is a diagnostic. The proof
relies on exact bounds over the continuous domain.

These results use synthetic models. The caller supplies the error limits.
Kivrenza cannot establish that a physical sensor respects them. Guarantees
are conditional on those limits, the approved model and its constraints.
This feature covers one measured axis and a single switch. Existing time,
work and proof-size limits apply.
