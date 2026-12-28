# Certified hierarchical junction-tree reasoning (0.76)

Kivrenza now builds a **multi-level elimination forest**, rather than
choosing one global shared separator. Each bag sends a complete
certified frontier message over its later-neighbour variables. A
message represents a disjoint subtree's quantities, scenario
contributions and cost under an exact boundary assignment.

The approved integer plan format and all earlier certificate
schemas remain unchanged.

## Run the example

    python -m kvz_junction seal junction.example.json --out junction.plan.json
    python -m kvz_junction solve junction.plan.json --trust-sha256 APPROVED_HASH --out junction.proof.json
    python -m kvz_junction_verify junction.plan.json junction.proof.json --trust-sha256 APPROVED_HASH

Inspect the sealed model and approve its SHA-256 independently of the
solver and certificate. The digest binds the exact model, not its
real-world correctness. Existing output paths are not overwritten.

## Elimination forest and row ownership

Construct a graph of the nonzero supports of explicit signed resource
rows. Budget, scenario floors and the robust objective remain global
interfaces. Select a variable, connect all its remaining neighbours
to form a clique, and remove it. The eliminated variable and its
later neighbours form its bag; its later neighbours are its separator.
Attach the bag to the earliest-eliminated variable in that separator,
or make it a root message if the separator is empty.

The bounded deterministic ordering heuristic prioritizes small
separator domain size, fewer fill edges, and smaller separator width.
It refuses an ordering step that exceeds the interface limits. It
does not claim optimal treewidth or try every elimination order.

Every original explicit row belongs to the bag of its earliest
eliminated nonzero variable. Constant rows belong to the first bag.
All nonzero row coefficients therefore lie in the owner's bag.
The checker derives the exact fill-in graph, row ownership, child
relationships and disjoint subtree variable sets from the proposed
complete elimination permutation. In particular, every child's
separator must lie in its parent's bag (the running-intersection
dependency), and every original variable is represented exactly once
in the root subtrees. A different valid bounded ordering is acceptable.

## Exact conditional messages

For every assignment of a bag's separator, prove the full frontier of
its subtree, excluding the separator variables themselves from the
subtree contributions and cost. Separator assignments are enumerated
in canonical integer Cartesian order; none can be omitted.

- A leaf shifts the right-hand sides of its owned rows by the exact
  separator contributions and uses the existing certified interval
  box search over its own variable. This can support a large bounded
  integer leaf without enumerating every value if dominance prunes it.
- An internal bag accounts for every value of its own variable. It
  checks exact owned-row inequalities and its partial budget. A
  valid branch starts with that variable's actual contribution and
  composes each child's already verified frontier using the child's
  separator projected from the fixed bag assignment. A child's
  boundary variables are not counted again.
- A branch union checks every candidate of every non-excluded branch
  against a retained dominating output point. Every retained point
  must be an actual candidate, not a relaxed or fabricated vector.

The completion-safe dominance relation from 0.74 preserves all
scenario margins, nonnegative-budget feasibility, weighted expectation,
cost and lexicographic tie-breaks. All coordinates are merged in global
sorted variable order, including interleaved subtree coordinates.
All arithmetic is exact rational arithmetic.

The virtual root composes every empty-context root message; the
checker independently selects the exact global optimum satisfying
the original model and strict scenario conditions, or proves no
feasible completion exists. Subtree messages are reused internally
whenever the same separator context is requested by a parent. This
is not a persistent cross-model cache.

## Measured synthetic examples

Twelve overlapping three-variable resource rows form a connected
triangle chain with 25 binary decisions. Each resource admits at
most one decision. Scenario contributions alternate between the
normal and stress worlds; the global budget is ten. The exact
winner costs ten and both margins equal ten.

| Metric | Connected | Extended model |
| --- | ---: | ---: |
| Variables | 25 | 32 |
| Global assignments | 33,554,432 | about 3.36e49 |
| Bags | 25 | 32 |
| Root messages | 1 | 8 |
| Induced width | 2 | 2 |
| Tree depth | 14 | 14 |
| Separator contexts | 73 | 80 |
| Total work records | 2,949 | 3,236 |
| Certificate bytes | 112,780 | 129,615 |

The extended example adds seven independent free monotone quantities
(0..1,000,000), deliberately magnifying the Cartesian space while
keeping their single-variable proofs easy. The exact winning margins
are 17. These are synthetic results, not general scaling claims.

On the identical smaller connected triangle-chain model with 19
variables and 524,288 possible assignments:

| Metric | 0.75 | 0.76 |
| --- | ---: | ---: |
| Work records | 780 | 1,528 |
| Certificate bytes | 28,277 | 51,286 |
| Solve seconds (one local run) | 0.132715 | 0.099045 |

Both independently verify identical exact winners. The hierarchical
certificate is larger on this example, and record types differ. The
new capability is recursive, bounded-width reasoning, not universal
performance superiority.

    python -m unittest test_junction -v
    python junction_audit.py --output junction_audit_results.json

100 small signed-model reference comparisons verify exactness using
exhaustive enumeration. Tests also check rational shifted bounds,
constant contradictions, graph fill, zero-weight worlds, global budget,
resource limits, cancellation, tampered bag dependencies and fabricated
frontier unions. The audit checks proof verification in a fresh process.

## Scope and limits

The current engine has a width cap of six separator variables, at
most 64 assignments per separator and 64 values per internal bag
variable. Every retained intermediate frontier is capped at 512
points. A cumulative work-record limit covers every context, local
proof node, internal value branch, child composition pair, union
candidate and virtual-root pair; the approved byte limit and deadline
also apply. Record counts are not counts of every arithmetic operation.
Exhausted limits fail closed, including a failure of the greedy
ordering to find a bounded next step. An alternative order may exist.

This is serial, not distributed execution or a proven polynomial
algorithm. It returns infeasibility without a deletion-minimal
original-row core. It does not perform persistent incremental proof
repair, and the verifier shares arithmetic/dominance kernels without
importing the search engine or interpreter. The implementation is not
formally verified.

For successive approved models, see [certified incremental proof repair](CERTIFIED_REPAIR.md).
