# Certified constraint intelligence (0.72)

Kivrenza's bounded integer model now supports proof-producing propagation
and verified explanations of contradictory requirements. The model format
and trust hash are exactly those of the [0.71 engine](CERTIFIED_INTEGER_OPTIMIZATION.md).
The new proof schema is separate, leaving earlier certificates valid.

## Run the conflict example

    python -m kvz_constraint seal constraint.example.json --out constraint.plan.json
    python -m kvz_constraint solve constraint.plan.json --trust-sha256 APPROVED_HASH --out constraint.proof.json
    python -m kvz_constraint_verify constraint.plan.json constraint.proof.json --trust-sha256 APPROVED_HASH

Inspect the sealed model before independently approving the SHA-256
returned by the seal command. The hash binds the exact input model,
not its empirical correctness. Existing output paths are not overwritten.

The model has a binary enable variable, a quantity from zero to one
million, a budget of six, an activation dependency, and a strict scenario
margin requirement. Its margin is quantity / 2 - 5/2, so strictly
positive margin requires quantity at least six.

## Certified conflict diagnosis

The checker confirms that no assignment satisfies these three rows:

| Row | Requirement | Witness if this row alone is removed from the core |
| --- | --- | --- |
| budget | enable + quantity <= 6 | enable=1, quantity=6 |
| constraint:activation:upper | quantity <= 1000000 * enable | enable=0, quantity=6 |
| positive:demand | quantity > 5 | enable=0, quantity=0 |

Every witness satisfies the other rows of the core and violates the
removed row. The complete infeasibility certificate covers 2,000,002
assignments in four proof nodes (three tightenings, one contradiction),
without explicit leaf evaluation. The redundant resource row and
nonbinding ordinary scenario floor are not in the core.

A core is **deletion-minimal**: no row can be removed without restoring
feasibility of the remaining core, with the original variable bounds
held fixed. There may be other cores or a smaller core. Removal
witnesses are not claimed to satisfy every original constraint outside
the core. The proof does not prescribe which requirement to change;
the operator makes that decision.

## Exact propagation and proof coverage

Convert each resource lower bound to a signed upper inequality and
encode scenario floors as -g*x <= baseline-floor. Strict positivity
is the separate inequality -g*x < baseline. For row a*x <= b, with
minimum consumption m at a signed corner, the minimum contribution
of all other variables is m-a_i*corner_i. For nonzero a_i, let

    q = (b - m + a_i*corner_i) / a_i

When a_i is positive, the upper bound becomes at most floor(q).
When negative, the lower bound becomes at least ceil(q). For a
strict inequality a*x < b these become ceil(q)-1 and floor(q)+1
respectively, preserving exact strictness with rational coefficients.
If minimum consumption already violates the row, the entire box is
infeasible. Narrowing is repeated until no row makes further progress.

Each tighten record names the approved row, variable and exact new
interval. The independent verifier reconstructs the prior box and
derives the required interval itself. It counts the removed region
as infeasible, checks any subsequent branch partitions remaining
assignments, and checks every conflict, objective bound and leaf.
For an infeasible outcome, only rows in the reported core may be
used, and the checker verifies each single-row removal witness.
For an optimal outcome, all approved rows are active and the exact
v0.71 objective ordering is preserved. The checker imports no search
engine or language interpreter.

## Algorithm and limits

First produce either an optimal proof or an infeasible proof.
For the latter, start with the rows actually used in propagation
and contradiction records. Test removing each remaining row by
bounded exact feasibility search. If still infeasible, replace the
proof and discard unused rows; otherwise retain the feasible witness.
Previously recorded witnesses remain valid as other rows are removed.

The total search node limit and deadline apply across optimization
and all core-minimization searches, not only the final proof.
Cancellation, timeout, node exhaustion, or proof-byte exhaustion
fail closed; an incomplete search never becomes a certificate.
The verifier checks the final proof and witnesses, not a trace of
all discarded minimization attempts. Single-row propagation can
be weak or slow for interacting constraints, and worst-case search
remains exponential. This is an exact bounded-integer prototype,
not general MILP, nonlinear optimization, or a formally verified kernel.

## Measured checks

The earlier 13-variable allocation example now needs 79 proof nodes
instead of 191, with the identical exact winner, covering the same
6,276,856,753,442 assignments. The local synthetic benchmark and
independent checker results are in constraint_audit_results.json.

    python -m unittest test_constraint -v
    python constraint_audit.py --output constraint_audit_results.json

Tests compare 64 small generated signed models against exhaustive
enumeration, check deletion-minimal conflict cores, strict rational
rounding, tampered bounds and witnesses, cancellation, trust and
independent command-line verification.

For multi-row derivation and transitive dependency checking, see [0.73 multi-constraint reasoning](CERTIFIED_MULTI_CONSTRAINTS.md).
