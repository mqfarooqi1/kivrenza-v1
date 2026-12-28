# Certified decision resilience (0.80)

If you must commit to one choice before either input is known, see
[certified minimax regret](CERTIFIED_REGRET.md).

How much can the inputs change before the chosen allocation changes?
A resilience certificate gives the exact distance to that change and a
specific pair of inputs that demonstrates it. The domain is the closed
unit square from a [two-parameter decision map](CERTIFIED_REGIONS.md).

## Try it

Use a fresh directory for outputs or choose unused output filenames.
Run these commands from the repository root. Review the sealed family
and replace APPROVED_HASH with its independently approved SHA-256 digest.

    python -m kvz_regions seal regions.example.json --out family.plan
    python -m kvz_regions solve family.plan --trust-sha256 APPROVED_HASH --out family.map
    python -m kvz_resilience family.plan family.map --trust-sha256 APPROVED_HASH --at 1/8 1/4 --out change.proof
    python -m kvz_resilience_verify family.plan family.map change.proof --trust-sha256 APPROVED_HASH --at 1/8 1/4

Installed commands are kivrenza-resilience and kivrenza-resilience-verify.
The checker requires the caller's query as well as the original family,
the complete certified map and the detached proof. Repeat any non-default
options at verification. The proof cannot silently change the question.

## Interpret the answer

For the [synthetic example](regions.example.json) at (1/8, 1/4), the
budget is 9.25. With unit weights and the default sum of absolute
changes, the verified threshold is **1/16**. The limiting point is
(3/16, 1/4), where the budget is exactly 9. The original decision survives
at that boundary. The witness costs 63/1000 and changes the decision.
It lies within the requested tolerance of 1/1000 above the threshold.

You can replay both points against the same map.

    python -m kvz_regions_verify family.plan family.map --trust-sha256 APPROVED_HASH --at 3/16 1/4
    python -m kvz_regions_verify family.plan family.map --trust-sha256 APPROVED_HASH --at 3193/17000 4247/17000

With --metric linf and the same starting point, the threshold is 1/20.
The metric changes the meaning of distance. Neither value is a probability.

| Result status | Meaning |
| --- | --- |
| minimum | A change occurs at exactly the stated radius. Every smaller change misses the target. |
| infimum | No change meeting the target occurs at or below the radius. Changes meeting the target exist arbitrarily close above it. |
| unreachable | The target never occurs in this approved square. |

At an open threshold of zero the initial decision is well defined, but
there is no positive safety margin. A null decision denotes infeasibility.
Compare the integer quantity vectors. A change in the worst scenario
alone does not count as a reversal.

## Choose a question

| Option | Semantics |
| --- | --- |
| --at X Y | Required origin. Both rational coordinates must be in [0,1]. |
| --target any | Default. Seek any different allocation or change of feasibility. |
| --target switch | Seek another feasible allocation. Requires a feasible origin. |
| --target feasibility | Seek loss or restoration of feasibility, ignoring switches between feasible allocations. |
| --metric l1 | Default. Add wx times the absolute x change and wy times the absolute y change. |
| --metric linf | Take the larger of the two weighted absolute changes. |
| --weights WX WY | Positive exact rationals. The default is 1 1. Larger weights make an axis more expensive to move. |
| --tolerance EPS | Positive exact rational, default 1/1000. Bounds the witness excess at an open threshold. The radius remains exact. |

Use rational strings such as 1/4 or 0.25. The solver uses the standard
integer-plan numeric limits for caller inputs. Derived coordinates can
have longer rational strings. The proof checker reads those directly.

## Why the certificate works

The solver verifies the full region proof and locates the origin in one
relative interior. It keeps every cell whose decision matches the chosen
target. No matching cells means the event is unreachable.

For each target cell, the solver minimises distance over its closure.
An origin outside a polygon's interior has a nearest point on its boundary.
The weighted absolute-value norm changes slope on the two coordinate
lines through the origin. The weighted maximum norm changes slope on
the diagonals where the two weighted magnitudes agree. Along an edge
the distance is affine between these intersections. Vertices and these
intersections therefore suffice. Segment and point cells are covered too.

Averaging tied minimisers detects a flat minimum in a segment whose
endpoints are excluded. When several cells tie, an attained minimum takes
precedence. Otherwise, interpolation from a limiting point towards a cell's
vertex mean gives a valid witness inside the target cell. Convexity bounds
its distance. This segment also proves the existence of witnesses
arbitrarily close to the limiting point.

The standalone checker verifies the map again and uses a different
lower-bound calculation. It forms four linear inequalities describing
the weighted ball and intersects them with every eligible relative
interior. For a minimum it excludes the open ball. For an infimum it
excludes the closed ball, including equality. It verifies the limiting
point lies in the target closure, identifies the decision at the limit,
checks witness membership and distance, and confirms the query and both
input digests. The checker imports no search engine. Both paths rely on
the existing rational geometry and region verifier.

## Reproduce the checks

    python -B -m unittest -v test_resilience
    python -B resilience_audit.py --output new-audit.json
    python -B check_portable_install.py

The [recorded experiment](resilience_audit_results.json) covers four
queries on the same 25-variable map. Nine distinct fresh optimisations
check the origins, limits and witnesses. These point comparisons supplement
the universal distance proof. Tests also cover isolated feasibility,
strict positivity, simultaneous changes, unreachable targets, tampering,
cancellation and exclusive output paths.

## Scope

The certificate is conditional on the approved model, the permitted
square, the target and the weights. Resource coefficients, variable
domains and scenario weights stay fixed. The two policy axes vary
affinely. Changes to the model structure require a new map. Existing
node, byte and time limits apply. Each operation counts verification of
the map against the logical work allowance. Each query rechecks that map.
The detached certificate needs its base map for verification.
