# Kivrenza from private prototype to 1.0

## The promise

An analyst should be able to hand a colleague a conclusion and an
executable account of what would overturn it. The colleague can rerun
the analysis locally, inspect a concrete counterexample and decide
whether the assumptions make sense. That is the proposed product test
for 1.0. It is also a reason to stop expanding the language for a while.

Today [challenge](challenge.kvz) explores changes to a claim,
[ranking](ranking.kvz) tests stability and [impact](impact.kvz) exposes
groups lost during validation. These work separately. The next design
question is whether one plain-language construct can connect them.

## Replayable reversals in 0.39 and 0.40

The [0.39 example](REVERSAL.md) implements the following fragment for removal-only mean comparisons. The [0.40 preview](EVIDENCE.md) adds portable CSV reversal evidence and a standalone checker. The next design gate is a coherent grammar and compatibility review.

```text
claim faster {
    mean(days["2026"]) < mean(days["2025"])
}

challenge faster {
    allow removal
    budget 2 records
}

show first reversal
replay reversal
```

Use a tiny fixture. In 2025 the waits are 10 and 10 days. In 2026 they
are 6, 9 and 12. The mean fell from 10 to 9. Remove the six-day record
and the new mean becomes 10.5. A reader should see that one source row,
the old and new arithmetic and the assumption that removal was allowed.
A replay must apply the change to an isolated copy.

The first implementation should distinguish a tie from a strict reversal,
reject empty comparison groups, break equivalent choices deterministically
and verify the witness against the input hash. Claim minimality only after
ruling out every smaller allowed change. Distinguish a completed search
with no reversal within budget from an interrupted search. A hypothetical
removal describes sensitivity. It is never a recommendation to delete data.

## Certified incremental computation in 0.66

The [incremental workflow engine](INCREMENTAL_WORKFLOWS.md) adds
content-sensitive refresh and a bounded transactional generation cache
to the independently replayable certified DAG. This is a step toward
the 0.70 performance gate, not proof of cross-platform performance or
general-purpose language readiness.

## Certified change intelligence in 0.67

[Certified revisions](CERTIFIED_REVISIONS.md) reconstruct two approved
DAGs and independently establish exact before/after differences in
result values, truth transitions, query identity and lineage. This
supports auditable revisions without trusting cached execution claims
or inferring causal effects.

## Certified factorial counterfactual reasoning in 0.68

[Counterfactual experiments](CERTIFIED_COUNTERFACTUALS.md) independently
verify exhaustive approved hybrid workflows and exact interaction
effects over up to four factors. The design makes multiple-change
interaction and minimal truth-flipping subsets inspectable without
claiming real-world causation or arbitrary-program support.

## Certified robust decisions in 0.69

[Robust decision synthesis](CERTIFIED_DECISIONS.md) independently
replays the approved factorial experiment, then establishes
feasibility, exact finite-space optimality and Pareto dominance under
an explicit cost, uncertainty and objective policy. This is a bounded
decision system, not a claim of general optimization or deployment
safety.

## Scalable certified binary optimization in 0.70

[Exact proof-producing branch-and-bound](CERTIFIED_OPTIMIZATION.md)
extends finite decision search to approved additive binary models,
with bounded runtime and independently checked rational pruning
witnesses. The local synthetic benchmark measures coverage and proof
size, not general cross-platform or production performance.

## Certified integer decisions in 0.71

[Integer range proofs](CERTIFIED_INTEGER_OPTIMIZATION.md) add nonnegative
bounded whole-number variables and signed linear resource constraints,
including minimum requirements and activation dependencies. Exact
single-row fractional relaxations plus disjoint partitions certify
robust optimality or infeasibility without enumerating every quantity.
Next research gate: proof-producing constraint propagation and
explanation of infeasible resource requirements.

## Constraint intelligence in 0.72

[Certified propagation and conflict explanations](CERTIFIED_CONSTRAINTS.md)
add exact signed interval narrowing, strict scenario floors and
deletion-minimal conflict cores with independent row-removal witnesses.
The next research gate is proof-producing multi-row bound combination
and decomposition of interacting constraint systems.

## Multi-constraint reasoning in 0.73

[Certified integer cuts](CERTIFIED_MULTI_CONSTRAINTS.md) use exact
nonnegative row combinations and lattice rounding to derive stronger
constraints and check their original-row dependency DAG. Every final
infeasibility explanation retains only its valid core-supported cuts.
Next research gate: certified independent-component decomposition and
composition of robust objective frontiers.

## Certified decomposition in 0.74

[Component frontier proofs](CERTIFIED_DECOMPOSITION.md) separate explicit
resource constraints into connected components while coupling them
through exact scenario contributions and cost. The independent verifier
checks every local exclusion and every composition pair.
Next research gate: certified separator-based decomposition for
connected models with small shared decision interfaces.

## Certified separator interfaces in 0.75

[Separator-conditioned frontiers](CERTIFIED_SEPARATORS.md) split connected
resource graphs at bounded shared decision interfaces. Every boundary
case is accounted for, and projected conditional frontier certificates
are reused without silently importing unrelated boundary assumptions.
Next research gate: recursive certified junction-tree decomposition
with multiple interacting separator levels.

## Certified hierarchical elimination in 0.76

[Junction-tree frontier certificates](CERTIFIED_JUNCTIONS.md) build
multi-level elimination forests via exact row supports and clique
fill-in. Every bag/subtree message is checked at every separator
context, with final robust budget and scenario composition.
Next research gate: persistent incremental proof repair for changed
resource rows, objective coefficients and scenario assumptions.

## Certified incremental proof repair in 0.77

[Proof repair](CERTIFIED_REPAIR.md) binds old and new approved model
digests, checks conditioned dependency identity, and stops invalidation at
equal exact semantic frontier messages. The independent verifier reconstructs
and verifies the complete new certificate. Next research gate: certified
robust sensitivity envelopes across ranges of approved scenario parameters.

## Certified continuous sensitivity envelopes in 0.78

[Exact sensitivity maps](CERTIFIED_SENSITIVITY.md) certify decisions
over the entire closed interval of a shared affine parameter. The
checker proves open and singleton cells using exact feasibility and
rival-beating inequalities, anchored by one complete resource frontier.
Next research gate: certified multi-parameter polyhedral stability
regions over independent uncertainty dimensions.

## Two independent parameters in 0.79

[Certified decision regions](CERTIFIED_REGIONS.md) extend the affine
analysis to a square. Each polygon, edge and point has its own verified
decision or infeasibility result. A useful next experiment is to find
the smallest admissible change that overturns a specific decision and
distinguish an attainable minimum from an open boundary.

## Decision resilience in 0.80

[Reversal certificates](CERTIFIED_RESILIENCE.md) now give exact distance
thresholds and independently checked witnesses.

## Fixed decisions under uncertainty in 0.81

[Minimax regret](CERTIFIED_REGRET.md) now proves how close one fixed
allocation can stay to the best available choice across a closed box.

## Adaptive decisions in 0.82

[One-observation policies](CERTIFIED_ADAPTIVE.md) compare the best
fixed allocation with switching once on either input.

## Bounded measurement error in 0.83

[Uncertain readings](CERTIFIED_MEASUREMENTS.md) now support directional
error limits, partial observations and missing-data fallback.

## Automatic precision discovery in 0.84

[Precision certificates](CERTIFIED_PRECISION.md) give exact limits on
measurement errors for a requested worst regret.

## Sequential decisions in 0.85

[Sequential plans](CERTIFIED_SEQUENTIAL.md) now stop early where a
single measurement meets the target.

## Measurement costs in 0.86

[Cost-aware plans](CERTIFIED_COST.md) compare fixed and mixed orders
against several supplied workloads.

## Workload changes in 0.87

[Workload shift detection](CERTIFIED_SHIFT.md) distinguishes a change
in measurement patterns from evidence that a different order could
reduce costs. A warning leaves the approved plan in place.

## Automatic strategy repair in 0.88

[Strategy repair](CERTIFIED_STRATEGY.md) optimises measurement order
within a separate cost allowance for each profile. The proposal fixes
a future sample size and decision rule. A successful paired evaluation
requests review and leaves the current plan in place.

## Explain what would reverse a decision in 0.89

The [strategy explanation commands](CERTIFIED_STRATEGY_EXPLANATION.md)
identify the workloads that limit a proposal and how many fresh audit
outcomes would have to change to reverse the recommendation. The
certificate identifies the changed cases and proves minimality on replay.

## Proposed checkpoints

These are targets. Intermediate numbers can be skipped. A failed gate
keeps its current scope until the problem is resolved.

| Target | What must work before moving on |
| --- | --- |
| 0.39 to 0.40 | Reproduce the worked reversal and verify small cases against exhaustive enumeration. Support ties, no witness and incomplete searches. |
| 0.50 | Settle one coherent grammar for claims, validation and evidence. Publish a private specification with runnable positive and negative examples. Check naming, related work and licensing before making originality claims. |
| 0.60 | Share a versioned evidence format across the CLI, playground, Python and R. Detect stale inputs and tampered witnesses. Offer redacted exports with explicit replay limits. |
| 0.70 | Compare scalar and accelerated results on generated edge cases. Set performance and memory budgets on named hardware. Test fresh installs on Windows, Linux and macOS. |
| 0.80 | With owner approval, run private trials with at least ten analysts outside development. At least eight should independently write a claim, explain a reversal and reproduce another person's result. Record where they struggle. |
| 0.90 | Freeze the [candidate syntax](SYNTAX_CANDIDATE.md), review [compatibility, security and privacy](RELEASE_REVIEW.md), and replay [older examples](MIGRATION.md). |
| 1.0 | Reproduce the [reference results](REPRODUCE.md) from a clean wheel and ship the [support policy](SUPPORT.md), [known limits](KNOWN_LIMITS.md) and [migration guide](MIGRATION.md). Public distribution requires separate owner approval. |

## Boundaries

1.0 targets evidence-driven analytical work. General-purpose systems
programming, a native compiler, autonomous AI agents and hosted services
are separate research decisions. The prototype currently runs on Python.
The [0.45 review](ASSESSMENT.md) identifies prior work, naming risks and proposed tests before 0.50. Adoption must be demonstrated with users.

After 1.0, use patch releases for compatible fixes and minor releases for
compatible additions. Reserve 2.0 for deliberate breaking changes with a
migration path. A private release candidate can remain private indefinitely.
