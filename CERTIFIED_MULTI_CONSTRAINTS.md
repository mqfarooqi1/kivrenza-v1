# Certified multi-constraint reasoning (0.73)

The new engine derives exact integer inequalities by combining several
rows of an approved [bounded integer model](CERTIFIED_INTEGER_OPTIMIZATION.md).
These cuts strengthen interval propagation and fractional resource
bounds, and their transitive dependencies are checked independently.
The existing plan format and prior proof schemas are unchanged.

## Run the interaction example

    python -m kvz_multi seal multi.example.json --out multi.plan.json
    python -m kvz_multi solve multi.plan.json --trust-sha256 APPROVED_HASH --out multi.proof.json
    python -m kvz_multi_verify multi.plan.json multi.proof.json --trust-sha256 APPROVED_HASH

Inspect the sealed model and obtain its SHA-256 from the seal output.
The operator must approve this digest independently of the certificate.
Existing files are not overwritten.

## Reasoning across three interacting rows

Suppose x, y and z are binary decisions. Three approved rows say

    x + y <= 1
    x + z <= 1
    y + z <= 1

The scenario requires x + y + z >= 2. Each pairwise capacity row alone
cannot establish the contradiction. Adding half of each capacity row
gives x + y + z <= 3/2. Since the quantities are integers, the left
side is integral, so the cut x + y + z <= 1 is sound. Add this new cut
to the negated demand row -x - y - z <= -2 to obtain 0 <= -1.

The certificate records both derivations. The second references the
first, forming a dependency DAG, and the root box is impossible
regardless of all other quantity values.

The checker also confirms a deletion-minimal conflict among the three
capacity rows and the demand floor. Removing any capacity row allows
the two corresponding binary choices; removing the demand floor
allows all zero. Each removal witness is checked against the other
original rows in the core, not necessarily all original constraints.
A deletion-minimal core is not claimed to be the unique or smallest
possible core.

## Exact integer-lattice normalization

Each eligible source inequality is written a*x <= b (or a*x < b).
Scale the rational coefficients by the least common multiple D of
their denominators. Divide the resulting integer coefficients by
their greatest common divisor G (use one for the all-zero vector).
The resulting left side is integral. The right side becomes

    floor(D*b/G)        for inclusive rows
    ceil(D*b/G) - 1     for strict rows

Thus the normalized inequality is equivalent on the integer lattice.
No coefficient is rounded. This also handles negative right sides
and strict rational scenario margins.

A derived cut contains two or three earlier rows with strictly
positive, canonical rational multipliers. Add their normalized
coefficients and bounds exactly and integer-normalize the result.
This includes half-sum Chvatal-Gomory cuts and signed pair elimination.
Each cut reports its exact sparse coefficient map and bound.
The independent checker reconstructs them from the source rows,
rejecting fabricated coefficients, bounds, negative multipliers,
missing parents, forward references or duplicate IDs.

## Dependence and objective-bound verification

For every derived cut, its support is the union of its parents'
original-row support. A feasibility trial after deleting a row admits
only cuts whose complete support lies within the remaining rows.
If infeasible, the core proof retains only eligible cut derivations
and supplies a verified feasible witness for deleting each core row.
An infeasibility proof cannot use a removed requirement indirectly.

For optimization, all original rows are active. The derived cuts also
enter the exact single-row fractional-knapsack bound kernel, so the
checker recomputes objective bounds using precisely the certificate's
ordered derived rows. The original maximin, weighted expectation,
cost and quantity-vector tie-break remain unchanged.

## Measured synthetic results

The 512-assignment example has six free binary quantities plus
the three interacting binary decisions. The v0.72 checker accepted
a 511-node proof (34,392 bytes). v0.73 uses one contradiction node
and two derivation records (1,476 bytes). The larger fixture instead
has six free integer quantities of 0..1,000,000. It covers exactly
8,000,048,000,120,000,160,000,120,000,048,000,008 assignments with
the same two cuts and one contradiction (1,578 bytes). The free
quantities intentionally magnify the search space; this is not a
general scalability claim.

The separate feasible triangle example verifies the same exact
optimum as v0.72. Its cut certificate is slightly larger; the
heuristic does not guarantee a speedup or smaller proofs.

    python -m unittest test_multi -v
    python multi_audit.py --output multi_audit_results.json

The audit compares the previous engine on identical models, runs the
independent checker in a fresh process, and rejects a forged cut.
The tests compare 64 small generated signed models with exhaustive
enumeration, verify each derived inequality on every assignment
satisfying its supporting rows, and check core irreducibility.

## Scope and resource limits

Cut generation is a deterministic, limited heuristic: three-row
half-sums with matching parity, an opposite-direction contradiction
check, and up to two passes of signed pair elimination. At most 24
cuts and 2,048 candidate derivations are attempted, with a 512-bit
normalized coefficient/cap limit. Oversized source forms are not
eligible for derivation; original constraints still apply. If the
cut heuristic reaches its cap, exact search continues with available
cuts. Accepted cuts count against the approved cumulative node
budget, including all later core-minimization searches. The final
certificate includes the retained cuts plus search proof, and the
checker validates the full byte/node limits and deadline. Partial
search does not become a successful certificate.

This is not a general-purpose cutting-plane closure, general
continuous mixed-integer or nonlinear optimization, or a formally
verified arithmetic kernel. Worst-case search remains exponential.

For independent component frontiers and global composition, see [0.74 decomposition](CERTIFIED_DECOMPOSITION.md).
