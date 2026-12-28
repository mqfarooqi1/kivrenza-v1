# Certified bounded-integer decisions (0.71)

Kivrenza can now prove feasible, globally optimal whole-number allocations
under explicitly approved additive scenarios and signed linear constraints.
This is a separate CLI/API, not new statistical-language grammar. It retains
the v0.70 binary engine and certificates unchanged.

## Run the example

From the repository checkout (or install the package and use
kivrenza-integer and kivrenza-integer-verify):

    python -m kvz_integer seal integer.example.json --out integer.plan.json
    python -m kvz_integer solve integer.plan.json --trust-sha256 APPROVED_HASH --out integer.proof.json
    python -m kvz_integer_verify integer.plan.json integer.proof.json --trust-sha256 APPROVED_HASH

Inspect the sealed plan and obtain its SHA-256 from the seal output.
An operator must approve that hash independently of the solver and
certificate. Merely trusting a hash supplied with an untrusted proof
does not authenticate the model. Existing output paths are not overwritten.

## Model

The example includes a binary service activation and 12 bounded integer
allocation quantities. The signed setup constraint is
q00 - 10 * a-enable <= 0; a disabled service cannot receive q00.
The total allocation cannot exceed 10. Two weighted worlds have
different additive effects and baselines. Both must satisfy their floor;
strict positive margins can also be required, even for zero-weight worlds.

- Up to 32 variables with distinct identifiers; kind is binary (0..1)
  or integer (0..1,000,000), with inclusive bounds and fixed values allowed.
- Up to 16 scenarios with exact rational baselines, weights, floors and
  per-variable effects. Weights must sum to one; costs and budget are
  nonnegative. All numerical model coefficients are strings, not floats.
- Up to 12 signed linear rows, each with a sparse coefficient map and
  optional min/max endpoints (at least one required).
- Positive timeout, node and certificate byte limits are part of approval.
  Canonical JSON normalizes equivalent fractions and sorts identifiers.

The fixed lexicographic objective is: maximize the worst scenario margin,
then weighted expected margin, then minimize cost, then choose the
lexicographically smallest quantity vector in sorted variable-ID order.
No weighted scalar approximation of this ordering is used.

## Why pruning is sound

For an integer box [lo,hi], every resource inequality a*x <= b
admits a minimum consumption corner: choose lo for nonnegative
coefficients and hi for negative ones. A corner minimum above b proves
the whole box infeasible.

Otherwise, move coordinates away from that corner. Each movement
consumes |a_i| per unit and changes the objective by its signed
coefficient. Relax integrality, take positive free movements, then
take positive gain/resource ratios in descending exact order up to the
remaining capacity. The resulting fractional optimum is an upper bound
for all integer points satisfying that row. Lower constraints are
negated into upper constraints. Apply this logic separately to each
scenario and the weighted expected objective; take the minimum of all
row bounds and the unconstrained box bound. The minimum scenario upper
bound upper-bounds the worst margin. The lower corner also bounds
nonnegative cost and the final lexicographic tie-break.

The solver emits a preorder tree: each split disjointly partitions a
box into lower and upper integer intervals; each terminal is a checked
resource contradiction, impossible floor, objective upper bound or
one explicitly checked assignment. The independent verifier checks
the feasible winning witness, each partition and terminal, complete
coverage and the summary. It accepts alternative sound proof trees;
it does not run the solver or import the interpreter. Infeasibility
proofs cannot use incumbent objective pruning. Both use exact fractions.

## Measured synthetic demonstration

See integer_audit_results.json for a reproducible local run:
6,276,856,753,442 possible assignments, 191 tree nodes, 96 terminals,
two explicit leaves and a 12,601-byte certificate. The winning
allocation enables the service and sets q00=10, all others zero.
Cost is 12, worst margin 119, and expected margin 839/4.
A separate process checks the certificate. A modified split and
forged objective upper bound are rejected.

    python -m unittest test_integer -v
    python integer_audit.py --output integer_audit_results.json

The reference tests compare against exhaustive enumeration of 64 small
generated signed models, including positive and negative effects,
rational costs, fixed bounds, zero-weight worlds and infeasibility;
they also test upper bounds on sampled sub-boxes.

## Scope and limits

This is not general continuous mixed-integer linear programming, a
nonlinear optimizer or an empirical proof that a real-world model is
valid. Each single-row relaxation is sound but may be weak for interacting
constraints. Worst-case branch-and-bound remains exponential. The
certificate and the checker are bounded by the approved limits; cancellation,
deadline, node or byte exhaustion do not produce a successful certificate.
The solver and checker share a mathematical bound kernel; the checker is
independent of search, not a formally verified implementation.

For propagation and verified conflict explanations, see [0.72 constraint intelligence](CERTIFIED_CONSTRAINTS.md).
