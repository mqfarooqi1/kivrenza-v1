# Certified separator-based reasoning (0.75)

Kivrenza can now split a **connected** resource system using a bounded
shared decision interface. Each residual component has a verified
conditional frontier, and each complete boundary assignment has a
verified exclusion or composition. The existing approved integer
model and prior proof schemas remain unchanged.

## Run the example

    python -m kvz_separator seal separator.example.json --out separator.plan.json
    python -m kvz_separator solve separator.plan.json --trust-sha256 APPROVED_HASH --out separator.proof.json
    python -m kvz_separator_verify separator.plan.json separator.proof.json --trust-sha256 APPROVED_HASH

Inspect the sealed model and establish the SHA-256 independently
of the certificate. The digest identifies the exact approved model,
not whether the model accurately represents the real world.
Existing output paths are never overwritten.

## Separator discovery

The support graph uses only explicit signed resource constraints:
variables appearing together in a nonzero row belong to the same
connected component. The global budget, scenario floors and robust
objective remain shared interfaces, as in
[0.74 decomposition](CERTIFIED_DECOMPOSITION.md).

The deterministic heuristic tries the empty separator and candidate
sets of one or two non-fixed variables with at most 64 joint integer
boundary assignments. A nonempty candidate must increase the number
of residual components. Its estimate sums each residual component's
domain size times the number of its *projected* contexts, plus a
boundary-composition term. The lowest estimated cost wins, with
deterministic tie-breaks. The checker need not reproduce this
heuristic or claim a minimum separator: it validates the proposed
separator, exact residual supports and complete boundary-domain
coverage independently.

If no useful bounded separator exists, the engine can use an empty
separator and ordinary component decomposition.

## Exact conditional interfaces

Given a fixed boundary assignment s and a resource inequality

    a_local * x + a_separator * s <= b

the residual component uses the original row identifier and the
exact shifted bound

    a_local * x <= b - a_separator * s

Both lower and upper resource endpoints are already represented
as signed inequalities. Fractions and negative coefficients are
handled exactly. Rows containing only boundary variables are
checked directly; constant rows are checked the same way.

A boundary case is excluded if its nonnegative partial cost exceeds
the whole budget or a boundary-only row is violated. Otherwise,
every residual component is certified with the original domain
and its conditioned local rows, using 0.74's complete box-partition
and completion-safe dominance proof.

## Proof reuse by projected context

A residual component may depend on only some separator variables.
Its interface is the sorted set of separator variables with nonzero
coefficients in that component's original rows. Therefore its local
feasible set, objective contributions and costs do not depend on
unmentioned boundary values.

The certificate stores one local proof per distinct projected
context for each component. Boundary cases reference these proofs
by index. The independent verifier reconstructs every component
interface and shifted row, verifies each local proof once, then
checks every context reference against the exact projection of its
boundary assignment. Duplicate contexts, unused proofs, mismatched
references and forged interface descriptions are rejected.

The reuse is internal to the approved model and certificate. It is
not a persistent cross-model cache and grants no permission to reuse
a proof against a different model hash.

## Complete global coverage

For each non-excluded boundary assignment, begin composition with
the fixed boundary quantities and their actual cost and scenario
contributions. Merge every residual frontier and use the exact
pair-coverage proof. All variables occur exactly once in the final
sorted vector; boundary contributions are never double counted.
Nonnegative-budget pruning, scenario trade-offs and the original
lexicographic maximin/expectation/cost/quantity ordering are retained.

The independent checker verifies all boundary assignments in
canonical Cartesian order, all residual proofs, all merge pairs,
and the best feasible completion from each boundary. It then selects
the best exact score across *all* boundary cases. Missing boundary
cases and forged global winners cannot produce an accepted proof.
If every case is infeasible, the certificate proves infeasibility,
but does not claim a minimal original-row conflict core.

## Measured synthetic results

The 24-binary-variable connected model has eleven paired resources
and two hub decisions. A hub switches off its attached paired
resources but contributes a benefit to both worlds; the two hubs
are mutually exclusive. All variables are connected before
separation. The solver finds the two hubs, reducing the graph to
eleven two-variable residual components. The winning allocation
enables hub-b, selects six complementary decisions, costs six
and has both scenario margins equal to 16.

| Metric | 24-variable connected example |
| --- | ---: |
| Global assignments | 16,777,216 |
| Boundary assignments | 4 (1 excluded) |
| Residual components | 11 |
| Distinct conditional proofs | 22 |
| Conditional proof uses | 33 |
| Reused context references | 11 |
| Local proof nodes | 132 |
| Composition pairs | 1,277 |
| Total work records (including 4 boundary cases) | 1,413 |
| Certificate bytes | 39,006 |

For the same smaller connected model (14 variables, 16,384
assignments), the audit compares v0.74's single-component solution
against v0.75's exact separator solution:

| Metric | 0.74 | 0.75 |
| --- | ---: | ---: |
| Work records | 5,767 | 337 |
| Certificate bytes | 296,946 | 10,596 |
| Solve seconds (one local run) | 1.751264 | 0.048990 |

Both independently verify the identical optimal winner. Record types
are not identical computational units. These are synthetic local
measurements, not general performance guarantees.

    python -m unittest test_separator -v
    python separator_audit.py --output separator_audit_results.json

The tests compare 100 small models against exhaustive enumeration,
including rational shifted bounds, zero-weight scenarios, impossible
boundary-only rows, budget exclusions, cancellation, resource limits,
and tampered conditional-context references.

## Scope and limits

The engine supports at most two separator variables and 64 boundary
assignments, a 512-point intermediate frontier cap, the approved
cumulative work-record and proof-byte limits, and a deadline.
The record count includes each verified boundary assignment, each
local node once per distinct context, and each composition pair.
Search and proof checking also perform arithmetic and dominance
comparisons; work records are not a count of all CPU operations.

This is a serial single-level separator prototype. It does not
guarantee optimal separator selection, recursive junction-tree
decomposition, distributed execution or polynomial complexity.
Highly connected graphs and wide frontiers may still exhaust
limits. Incomplete work fails closed rather than returning an
uncertified solution. The verifier shares arithmetic and frontier
kernels but imports no solver or language interpreter.

For multi-level dependency graphs, see [0.76 junction-tree reasoning](CERTIFIED_JUNCTIONS.md).
