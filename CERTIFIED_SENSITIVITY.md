# Certified continuous sensitivity envelopes (0.78)

A decision may remain optimal for an entire region of assumptions, not
just at one approved model revision. Kivrenza now certifies a complete
one-parameter decision map, including every open interval and singleton
boundary. This is an exact parametric extension of the
[certified junction-tree frontier](CERTIFIED_JUNCTIONS.md), not a grid
of sampled optimizations or a sensitivity estimate.

## Specify and run a family

The input is a JSON object with an ordinary approved integer model
at t = 0 and an end object at t = 1. The end object contains budget
and the baseline and floor for every scenario ID:

    {
      "model": { ... ordinary integer model ... },
      "end": {
        "budget": "4",
        "scenarios": {
          "normal": {"baseline":"6","floor":"0"},
          "stress": {"baseline":"-2","floor":"0"}
        }
      }
    }

The model field contains the entire ordinary model, not the abbreviated
placeholder shown above. Use the runnable sensitivity.example.json
fixture. Each of these numeric inputs interpolates affinely over the
same parameter t in the closed interval [0,1]:

    value(t) = value(0) + (value(1) - value(0)) * t

All inputs use bounded exact rational strings. Variable domains, unit
costs, scenario effects and weights, signed resource rows and strict
positivity flags stay fixed. Only the budget, baseline and floor may
vary. Since both endpoint budgets are nonnegative, every interpolated
budget is nonnegative.

    python -m kvz_sensitivity seal sensitivity.example.json --out family.plan.json
    python -m kvz_sensitivity solve family.plan.json --trust-sha256 APPROVED_HASH --out envelope.proof.json
    python -m kvz_sensitivity_verify family.plan.json envelope.proof.json --trust-sha256 APPROVED_HASH
    python -m kvz_sensitivity_verify family.plan.json envelope.proof.json --trust-sha256 APPROVED_HASH --at 5/24

Replace APPROVED_HASH with the SHA-256 of the exact family plan after
independently inspecting and approving it. The checker verifies the
entire map, not just the requested point. The optional query returns
the exact region, budget, winner quantities, cost, scenario margins,
maximin and weighted expected margin; it reports infeasible when no
decision exists. The installed commands are kivrenza-sensitivity and
kivrenza-sensitivity-verify. Seal and solve never overwrite existing
output paths.

## One complete frontier covers every parameter

Derive an ordinary integer plan with the maximum endpoint budget,
unchanged signed resource rows and domains, and neutral scenario
baselines/floors. The junction solver constructs and certifies a
completion-safe cost/effects frontier. The verifier reconstructs this
derived plan from the approved family and validates the embedded
junction certificate against that exact plan. Neutral scenario policy
does not affect the frontier; its single-model winner is not used.

Every feasible family decision satisfies the maximum budget and
original resource rows. Each discarded decision is covered by a
retained frontier point with no greater cost and no lower scenario
effects. With the same fixed nonnegative weights, the existing
dominance relation also preserves the weighted expectation, lower-cost
tie-break and deterministic lexicographic quantity tie-break. Hence
a feasible optimal decision for each t can be found among these points.
This argument would not automatically hold for arbitrary changing
weights, effects or constraint coefficients.

For each frontier point, its feasible t values form an exact interval
(possibly empty or a singleton). Intersect its budget line with each
scenario floor line and strict positivity condition. Endpoints retain
open/closed status; equality is not silently treated as strict.

Each feasible point has affine margin functions. The maximin objective
is their pointwise minimum, a piecewise-affine function. With fixed
weights, the varying expected baseline is common to all candidates, so
the secondary ranking is constant: weighted contribution, lower cost,
then lexicographically smaller quantities.

## Exact upper envelope tournament

The solver builds the active-worst-scenario partition of every feasible
candidate by exact line crossings. A balanced tournament merges pairs
of envelopes. For each pair, refine by their boundary union, intersect
the two active affine lines on each open cell and split at an interior
crossing. At each new singleton or open cell choose the winner using
the full lexicographic objective. Midpoint selection occurs only after
the algebraic split proves the ranking cannot change within the open
cell. Compact a knot only if its two neighboring open labels and its
singleton label are identical.

This avoids enumerating a full Cartesian grid of parameter values or
every assignment. The tournament is a construction method; it is not
the proof verifier.

## Independent universal checker

The sensitivity certificate schema kivrenza.sensitivity-proof/1 binds
the complete family digest, the embedded ordinary junction proof,
ordered knots and summary. Each knot gives an exact rational coordinate,
a singleton winner and the winner on the open interval immediately
after it. There is no open interval after the final knot. A null winner
means infeasibility; a non-null winner gives actual integer quantities,
an active worst scenario and the exact affine maximin line.

The checker requires strictly increasing canonical knots beginning at 0
and ending at 1. For every singleton and every intervening open cell:

1. Check the claimed winner belongs to the reconstructed frontier and
   is feasible throughout the cell.
2. Check its claimed active worst scenario is never above another
   scenario margin on that cell.
3. For each rival point, intersect its feasible interval with the cell.
   If its secondary rank is better, seek any parameter where every
   rival margin is greater than or equal to the claimed maximin line.
   Otherwise require every rival margin to be strictly greater. These
   are exact affine inequalities; a nonempty intersection proves a
   missed better decision and rejects the certificate.
4. A cell declared infeasible must intersect no candidate's feasible
   interval at all.

The checker imports no search engine or interpreter. It does not
sample the claimed intervals: the inequalities certify **every real
parameter value** mathematically, including non-rational values
between rational knots. The query interface uses exact rational input.
The checker also proves the original junction proof, reconstructs
summary counts and validates the exact outer plan digest.

## Experiment

Run:

    python -m sensitivity_audit --output sensitivity_audit_results.json

The [recorded synthetic audit](sensitivity_audit_results.json) uses a
connected 25-variable triangle chain with 33,554,432 possible integer
assignments. One ordinary junction proof retains 50 frontier points.
The envelope finds exact knots at

    0, 1/6, 1/4, 1/3, 1/2, 2/3, 3/4, 5/6, 1

covering 9 singleton cells and 8 open cells with 8 different optimal
quantity vectors. A separate verifier process checks all 17 cells
universally; 17 fresh point solves confirm the boundary and midpoint
results. The point solves are validation samples, not the universal
proof. Small-model tests independently enumerate assignments and
analytical crossings, including isolated feasibility and strict bounds.

For two independent inputs, see [certified decision regions](CERTIFIED_REGIONS.md).

## Limits

This release supports one shared affine parameter, not independent
multidimensional uncertainty, varying weights or variable resource
coefficients. A family can be optimal, infeasible or change decision
at a singleton; the map does not assert the assumptions are realistic.

The existing bounded junction width, domain, and frontier constraints
apply. The family and proof obey the existing plan and proof byte
limits. The checker counts junction records, candidate preparation,
cell checks and rival inequalities under the approved logical work
limit. The solver also bounds envelope-construction work (including
junction and preparation records) separately; the single deadline and
cancellation scope span the full operation. Knot count and derived
rational text lengths have explicit ceilings. Limit failures return
no successful certificate. No claim of unrestricted performance or
universally minimal partitions is made.
