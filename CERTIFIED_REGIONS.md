# Certified two-parameter decision maps (0.79)

**Can two situations with the same budget call for different allocations?**
In the [worked example](regions.example.json) they can. At (x, y) = (1/4, 0)
the best allocation gives normal and stress margins of 33/4 and 10.
At (0, 1) the best allocation gives 6 and 7. Both cost 9. The second
situation favours a different allocation because stress has a larger
impact and a higher minimum requirement.

## Run the example

Run these commands from the repository root. Inspect the sealed family
and independently approve its SHA-256 digest. Replace APPROVED_HASH with
that digest in each subsequent command. The output files must be new.

    python -m kvz_regions seal regions.example.json --out regions.plan.json
    python -m kvz_regions solve regions.plan.json --trust-sha256 APPROVED_HASH --out regions.proof.json
    python -m kvz_regions_verify regions.plan.json regions.proof.json --trust-sha256 APPROVED_HASH
    python -m kvz_regions_verify regions.plan.json regions.proof.json --trust-sha256 APPROVED_HASH --at 1/4 0
    python -m kvz_regions_verify regions.plan.json regions.proof.json --trust-sha256 APPROVED_HASH --at 0 1

Use **--cells** to export the verified map with rational vertex coordinates.
Use **--at X Y** to verify the proof and retrieve the allocation, cost,
budget, margins, worst scenario and the cell containing a rational point.
An infeasible query returns a null winner. The installed commands are
kivrenza-regions and kivrenza-regions-verify.

## Define the two inputs

The model describes the origin (0, 0). Each axis in slopes supplies
signed budget, baseline and floor changes over one unit. Supply both
axes and every scenario, using "0" for unchanged values. All numerical
policy values are exact rational strings. For each varying value,

    value(x,y) = value(0,0) + x * slope_x + y * slope_y
    0 <= x <= 1,  0 <= y <= 1

The fixture uses these functions.

| Quantity | Function |
| --- | --- |
| Budget | 10 - 4x - y |
| Normal baseline | x |
| Stress baseline | -5y |
| Normal floor | 0 |
| Stress floor | 4y |

The four corner budgets must all be nonnegative. Terms involving x*y
are outside the format. Variable domains, costs, resource rows, scenario
weights, contributions and strict positivity flags stay fixed.

## Read the map

The example has 25 binary variables and 12 resource constraints. The
maximum-budget frontier retains 50 alternatives. The sample run produced
19 open polygon interiors, 44 open segments and 26 individual points.
These 89 cells share 13 distinct optimal assignments. A decision may
appear in several cells because its worst scenario can change.

Vertices describe the **closure** of a cell. A polygon excludes its
boundary, a segment excludes both ends, and a point includes itself.
Always use the cell of the correct dimension. On a shared line a
strict condition or an exact tie can change which decision wins.

## Construction and verification

1. The maximum budget over the square occurs at a corner. The solver
   builds one [junction proof](CERTIFIED_JUNCTIONS.md) at that budget.
   Its frontier precedes the final scenario feasibility check. Every
   discarded alternative has a replacement costing no more and producing
   at least as much in each scenario, with valid tie-breaking. Shared
   baseline shifts and fixed weights preserve this comparison.
2. The four corners, four open sides and open interior partition the
   closed square. The solver chooses a provisional winner at the vertex
   mean of each cell. It checks for a counterexample anywhere in the
   cell. A failed condition supplies a line for a three-way split into
   negative, zero and positive parts. The middle child preserves ties,
   strict exclusions and isolated feasible solutions.
3. The standalone checker reconstructs the derived plan and validates
   its embedded junction proof. It replays every tree in preorder,
   requiring each split to cross the current relative interior. Missing
   children, extra records and invalid line coefficients fail verification.
4. For each leaf the checker looks for a violation of budget, floors,
   strict positivity or the stated worst scenario. It then checks whether
   any feasible rival can beat the claimed decision. When a rival wins
   the secondary ranking, all its scenario margins need only reach the
   claimed minimum. Otherwise all must strictly exceed it. Secondary
   ranking uses higher weighted expected margin, lower cost and then the
   lexicographically smaller quantity vector.
5. Each counterexample search intersects a convex cell with exact linear
   inequalities. First close all the inequalities and clip the polygon.
   If the result is nonempty, its vertex mean lies in its relative
   interior. A required strict inequality that fails there must vanish
   everywhere on that clipped set. The same argument excludes solutions
   lying wholly on a boundary belonging to a different cell. This check
   also works for lines and singleton points.

The solver and verifier share the exact geometry and inequality routines.
The checker runs without importing the solver and verifies the full
partition independently of its construction order. A trusted digest binds
the approved model and slopes. Choosing appropriate assumptions remains
the analyst's responsibility.

## Tests and limits

    python -B -m unittest -v test_regions
    python -B -m unittest discover -v
    python -B check_portable_install.py

The tests include equal-budget decisions, a feasible singleton, strict
exclusion, diagonal ties, a complete area check, small exhaustive
comparisons and modified proofs. See [test_regions.py](test_regions.py).

The model has exactly two continuous axes with affine policy values.
The inherited junction limits apply, along with a ceiling of 16,384
partition nodes and 128 vertices per convex cell. Search and verification
each enforce the approved work bound. They share the operation deadline
when building a proof. The number of cells may grow quickly, and the
partition can include extra subdivisions. Each query rechecks the full
proof. The example is a synthetic correctness demonstration.

To find the nearest decision change from any starting point, see [decision resilience](CERTIFIED_RESILIENCE.md).
