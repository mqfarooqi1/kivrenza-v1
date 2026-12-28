# Certified problem decomposition and composition (0.74)

Kivrenza can isolate independent resource subsystems and certify their
composition into an exact global optimum. It uses the same approved
[bounded integer model](CERTIFIED_INTEGER_OPTIMIZATION.md) as v0.71-0.73.
The existing proof schemas, APIs and engines are preserved.

## Run the example

    python -m kvz_decompose seal decomposition.example.json --out decomposition.plan.json
    python -m kvz_decompose solve decomposition.plan.json --trust-sha256 APPROVED_HASH --out decomposition.proof.json
    python -m kvz_decompose_verify decomposition.plan.json decomposition.proof.json --trust-sha256 APPROVED_HASH

Inspect the sealed model and independently approve its SHA-256. The
digest binds the exact model, not its empirical correctness. Output
paths must not already exist.

## Automatic component discovery

Build the support graph of **explicit signed linear resource
constraints**: two variables are connected when they occur in the
same nonzero resource row. Each connected component receives all its
local rows. Constant rows are assigned to the first component and
checked, including impossible zero-coefficient constraints.

The shared budget, scenario floors and robust objective are **not**
treated as independent per component. They are global interfaces.
Each component exports a set of alternatives containing its actual
quantity vector, exact contribution to each scenario and exact cost.
The original scenario baselines are applied once, globally. This
prevents naive local optimization from losing a globally useful
trade-off between scenarios.

## Completion-safe dominance

An interface point p can replace q if every scenario contribution of
p is at least that of q, its cost is no greater, and at least one of
these holds:

- weighted expected contribution is strictly higher;
- cost is strictly lower;
- the quantity vector of p is lexicographically no greater than q
  in the original sorted variable order.

The strict expectation or cost tests matter because the lexicographic
maximin ordering may tie. Merely improving a zero-weight scenario
does not guarantee a better global objective, and such an improvement
cannot override an inferior quantity-vector tie-break. All scenario
floors and strict positivity conditions are preserved by the
componentwise margin comparison, even for zero-weight scenarios.

The dominance relation is transitive and preserved by adding the
same remaining component contributions and costs. Variable vectors
are merged in the original global identifier order, even when the
variables belonging to different components are interleaved.

## Local certificates

For each component, branch over exact integer boxes. A conflict node
shows that a local row's minimum possible consumption exceeds its
bound. A cover node names a feasible point from the retained frontier
that dominates the box's optimistic contribution vector, minimum
cost and lexicographically least quantity vector. This proves every
feasible point in that box can be replaced, regardless of the other
components. Split nodes partition the box into disjoint ranges.

The checker reconstructs the support graph and every box, verifies
all retained points against the local constraints, checks pairwise
nondominance, recomputes each dominance witness and checks complete
disjoint coverage. It never invokes the search engine.

## Global interface composition

Begin with the empty assignment, zero cost and zero contributions.
For each component, form the Cartesian product of the prior
interface frontier and the new local frontier. Each pair is either:

- discarded because its partial cost exceeds the approved budget
  (all remaining costs are nonnegative); or
- covered by a dominating point in the next certified frontier.

The checker independently constructs each pair from its two parents.
It verifies every exclusion and proves every retained output point
is an actual eligible pair, not a fabricated relaxation. This is
repeated until all variables are composed. The checker evaluates
the exact original global conditions and lexicographic score on the
final frontier. A globally feasible candidate always has a
completion-safe dominating representative, so the selected winner
is globally optimal, or all candidates are infeasible.

## Measured synthetic results

The allocation example has 12 two-variable resources. Each permits
either of two choices with complementary normal/stress contributions,
or neither. The optimal allocation chooses six of each, with cost 12
and both margins exactly 12.

| Model | Global assignments | Components | Local nodes | Composition pairs | Total work records |
| --- | ---: | ---: | ---: | ---: | ---: |
| 24 binary decisions | 16,777,216 | 12 | 84 | 1,092 | 1,176 |
| 24 binary + 8 independent bounded quantities | about 1.68e55 | 20 | 396 | 1,820 | 2,216 |

The extended model includes eight free monotone quantities
(0..1,000,000), each improving both worlds by up to one unit;
this intentionally creates a huge Cartesian product while keeping
the local optimization easy. The exact winning margins are 20.
These measured synthetic examples are not a general scaling claim.

On an identical six-component (4,096-assignment) model, v0.73 used
296 certificate records and 36,732 bytes; v0.74 uses 210 work records
and 5,772 bytes. The audit independently verifies identical winners.
Record types differ, so counts are not identical computational units.

    python -m unittest test_decomposition -v
    python decomposition_audit.py --output decomposition_audit_results.json

The tests compare 96 generated small signed models with independent
exhaustive enumeration, test coupling rows, zero-weight ties, strict
floors, budgets, tampering, cancellation and resource limits. The
audit also verifies proofs in a separate process.

## Scope and limits

This is an exact **serial** decomposition prototype, not an executed
parallel or distributed solver. Explicit resource rows that connect
all variables produce one component. Budget and scenario coupling
can cause exponential frontier growth even for independent
components. At most 512 points may be retained in any intermediate
frontier; exceeding this cap, the approved cumulative work-record
limit, byte limit or deadline fails closed. Work records count
local proof nodes plus composition pairs, not every arithmetic
operation; dominance scans are deadline-checked. A successful
infeasibility certificate proves infeasibility but does not supply
an irreducible original-row core; use the v0.72/v0.73 engines for
that diagnostic. The verifier shares the exact arithmetic kernel
but is independent of the search and does not claim formal
verification of the implementation.

For connected graphs with bounded shared decision separators, see [0.75 separator reasoning](CERTIFIED_SEPARATORS.md).
