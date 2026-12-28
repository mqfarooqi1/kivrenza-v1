# Scalable certified binary optimization (0.70)

[Certified robust decisions](CERTIFIED_DECISIONS.md) enumerate a small
explicit factorial experiment. For larger **explicitly additive**
models, Kivrenza now provides an exact proof-producing branch-and-bound
engine. It avoids evaluating complete assignments when a mathematical
bound proves a whole region cannot improve the selected decision.

## Working example

    python optimization_audit.py

The [synthetic fixture](optimization_example.py) has 32 binary choices,
two weighted scenarios and a budget allowing eight choices. Each
choice contributes a known, approved additive margin. The exact best
choice selects the first eight alternatives, with normal margin 456,
stress margin 227, weighted margin 1595/4 and cost 8.

| Measure | Result |
| --- | ---: |
| Complete feasible-space possibilities before constraints | 4,294,967,296 |
| Full proof-tree nodes | 65 |
| Explicitly evaluated complete assignments | 1 |
| Assignments covered by valid prune witnesses | 4,294,967,295 |

This is a structured synthetic benchmark, not a general speed claim.
A difficult instance may require exponentially many nodes. The
solver refuses to publish an optimality proof if it exhausts a bound.

## Python and CLI

```python
from kvz_optimize import solve_optimization
from kvz_optimize_verify import seal_optimization, verify_optimization

model = {
    "items": [
        {"id": "choice-a", "cost": "1",
         "effects": {"normal": "3", "stress": "2"}},
        {"id": "choice-b", "cost": "1",
         "effects": {"normal": "4", "stress": "1"}}
    ],
    "scenarios": [
        {"id": "normal", "baseline": "0", "weight": "3/4",
         "floor": "0", "require_positive": False},
        {"id": "stress", "baseline": "0", "weight": "1/4",
         "floor": "0", "require_positive": True}
    ],
    "budget": "1",
    "limits": {"timeout_ms": 120000, "max_nodes": 20000,
               "max_proof_bytes": 1000000}
}
approval = seal_optimization(model)
# The operator independently reviews and retains the exact approved hash.
proof = solve_optimization(approval, trusted_sha256=operator_approved_hash)
assert verify_optimization(proof, approval,
                           trusted_sha256=operator_approved_hash)["verified"]
```

Installed CLI commands:

    kivrenza-optimize seal model.json --out approval.json
    kivrenza-optimize solve approval.json --trust-sha256 APPROVED_HASH --out proof.json
    kivrenza-optimize-verify approval.json proof.json --trust-sha256 APPROVED_HASH

Use `python kvz_optimize.py` and `python kvz_optimize_verify.py`
from a checkout. The independent command never imports the solver.
Output files are exclusively created, not overwritten.

## Approved model and objective

The schema `kivrenza.binary-optimization-plan/1` fixes one to
48 binary items, one to sixteen distinct scenarios, nonnegative
item costs and budget, exact rational scenario weights (sum one),
baseline margins, per-item additive scenario effects, per-scenario
floors and strict positivity requirements. Item and scenario IDs
are lexically sorted. The item bit positions are its sorted order.
The caller must independently approve the exact canonical model hash.
Inputs accept bounded integer, rational or plain decimal strings;
floats and implicit rounding are rejected.

At a selected mask, each scenario margin is its baseline plus the sum
of the selected item effects. Cost is the sum of selected costs.
Feasibility requires budget, every margin floor and every strict
positivity condition. A zero-weight scenario still participates in
feasibility and the worst-case margin. Among feasible choices, the
fixed lexicographic objective is to maximize worst-case margin, then
weighted expected margin, then minimize cost, then choose the smallest
numeric mask. The last criterion is deterministic tie-breaking, not
a substantive preference. An infeasible model has no winner.

This additive model is **not inferred from factorial workflow data**;
the operator explicitly supplies and approves the coefficients and
assumes additivity. This differs from the previous factorial engine,
which can measure interactions but has a smaller explicit scenario
space. Do not substitute this engine for nonlinear or interacting
effects without an appropriate model that establishes its validity.

## Exact bounds

A prefix fixes the first k binary choices. All remaining assignments
form one subcube. The partial cost is a lower bound on any completion
because all costs are nonnegative. An over-budget prefix is infeasible.

For each scenario, calculate an optimistic upper margin by dropping
unselected negative effects and fractionally filling the remaining
budget with positive effects ordered by exact gain/cost ratio.
Positive zero-cost effects are all included first. Allowing a
fraction of a binary choice relaxes the original problem, therefore
the result is an upper bound, not a feasible candidate. The same
procedure on weighted item effects bounds expected margin. Min of
scenario upper margins bounds the worst-case margin; partial cost
and mask bound the final two tie-break criteria from below. The joint
lexicographic optimistic tuple is a sound upper bound even if its
components cannot simultaneously be achieved.

A prefix with an upper margin below a required floor, or nonpositive
upper margin for a strict-positive scenario, is infeasible. An
optimistic objective tuple no better than the feasible incumbent
cannot contain a better completion. Exact Fraction arithmetic
avoids incorrect pruning from numerical roundoff.

## Proof, not replay

The output schema `kivrenza.binary-optimization-proof/1` contains
the approved model hash, exact feasible winner (or infeasible status),
and a sorted list of terminal prefixes, each with one reason:

* **budget**: partial cost exceeds approved budget.
* **floor**: an independently recomputed scenario upper bound fails
  the floor or strict positivity requirement.
* **objective**: the independently recomputed optimistic tuple is
  no better than the feasible selected winner.
* **leaf**: a complete assignment is infeasible or no better than
  the winner.

Each prefix represents a precise contiguous interval in the binary
cube. The checker verifies that the sorted intervals start at
zero, are disjoint and adjacent, and end at 2^n. It checks every
node's exact inequality and the incumbent's feasibility and
objective; an infeasibility proof cannot use incumbent-objective
prunes. It additionally recomputes coverage statistics. This proves
that no feasible better assignment was missed; the independent
checker does not invoke the search engine or need the same branch
order. An alternative valid proof partition also verifies.

The cooperative deadline, maximum 200,000 proof-tree nodes and
maximum 8 MiB proof size apply during construction and independent
verification. Resource exhaustion or interruption suppresses the
certificate, rather than presenting an unproven incumbent as optimal.
The model supports exact robust binary additive optimization, not
continuous/mixed-integer optimization or arbitrary program execution.
The proof certifies mathematical properties of the approved model
and partition, not real-world data validity, runtime-resource
attestation or general search complexity.

## Reproduction

    python -m unittest test_optimization -v
    python optimization_audit.py --output results.json

The [recorded audit](optimization_audit_results.json) captures exact
winner and proof coverage, local solve/check times, an independent
process verification without importing the interpreter or solver,
and rejection of a fabricated bound. Twenty-four deterministic small
random instances are compared with a separately implemented exhaustive
oracle in the tests. A 48-choice and zero-weight-constraint test
checks the stated item bound.

For bounded-integer quantities and signed resource constraints, see [the 0.71 integer decision engine](CERTIFIED_INTEGER_OPTIMIZATION.md).
