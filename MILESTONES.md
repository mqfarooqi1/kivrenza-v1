# Milestone review

For each milestone record what changed for users, what experiment tested it,
which earlier behaviours still work, what remains uncertain and what to
improve next. Separate synthetic demonstrations from external validation.

## 1.0 | Private release

The [clean-install gate](REPRODUCE.md) replays the 45 gallery outputs,
25 saved computational audits, benchmark answers, migration fixtures,
and the packaged editor and interchange checks. The [support policy](SUPPORT.md),
[known limits](KNOWN_LIMITS.md) and [migration guide](MIGRATION.md) are part
of the release. The reference results use bundled synthetic data.

## 0.90 | Private release candidate

The [candidate syntax](SYNTAX_CANDIDATE.md) pins the example corpus and
editor grammar. The [migration suite](MIGRATION.md) replays examples from
v0.40, v0.53 and v0.70 and verifies archived evidence. The
[release review](RELEASE_REVIEW.md) records compatibility and data-handling
boundaries. The local playground now applies request timeouts and enforces
encoded output limits inside its worker.

## 0.89 | Explain strategy repairs

The [explanation checker](CERTIFIED_STRATEGY_EXPLANATION.md) names binding
cost caps and replays the smallest change to a fixed holdout. The morning
cap limits the worked repair. Replacing 30 favourable pairs changes the
approval request to `keep_current`. The best attempt with 29 replacements
still requests approval. Tests also cover a reversal to approval, tied
caps, and a trial whose recommendation cannot be reversed by replacing
its outcomes. The counterfactual depends on the certified measurement
model and the supplied holdout.

## 0.88 | Automatic strategy repair

The [strategy checker](CERTIFIED_STRATEGY.md) verifies the proposed change,
the cost cap for every protected profile and a fixed-size trial on new cases.
Kivrenza leaves adoption to the reviewer. The original decision map,
error bounds, stopping rule and regret limit remain in force.

A synthetic example changes the share of x-first cases from 3/5 to 2/5.
On 100 later paired cases the expected bill falls from 3.80 to 3.25.
A reversal retains the original plan. The [audit](strategy_audit_results.json)
compares 2,940 optimisation cases with exhaustive search and checks all
101 outcome counts for the two-outcome example. Independent sampling
and recording the proposal before the trial remain operator responsibilities.

## 0.87 | Workload shift detection

The [monitor](CERTIFIED_SHIFT.md) checks an ordered sample of paired
readings against a verified cost plan. It records the first warning
for each signal. A checker can replay a previous report against the
beginning of an extended log. Existing stopping rules stay in force.

In [seven synthetic scenarios](shift_audit_results.json), rising costs
for both orders led to investigation. A sustained advantage for y led
to a review at observation 190. A four-case change went undetected.
The audit also enumerates 4,096 short binary paths for one signal.
These checks cannot establish whether a field sample is representative.
A future replacement plan should be tested on fresh cases.

## 0.86 | Cost-aware measurement order

The [cost planner](CERTIFIED_COST.md) selects an order before readings
arrive. In the two-profile example, the worst expected cost falls from
4.7 units per case for the best single order to 3.8 for an independent
mix of orders. The regret target stays at zero.

The [audit](cost_audit_results.json) compares 36 synthetic workloads with
exhaustive breakpoint enumeration. Across another 27 models it replays
108 individual paths through the earlier sequential checker. The wheel
test exercises a mixed plan and its first charge. Future frequencies and
field savings have not been validated.

## 0.85 | Sequential decisions

[Stopping ranges](CERTIFIED_SEQUENTIAL.md) show where an allocation
already meets the requested regret limit. The checker can select a
second measurement or abstain if it cannot help. In the two-choice
example, a single exact reading of x suffices for zero regret outside
the open interval (2/5, 8/15).

The [audit](sequential_audit_results.json) covers 27 synthetic models.
It checks both first-reading ranges against exhaustive allocation
scores and checks conditional ranges after unresolved readings.
The wheel tests replay early stopping and two-reading decisions.
Range lengths measure coverage. Real measurement frequencies and
cost savings have not been established.

## 0.84 | Automatic precision discovery

[Find the allowable error](CERTIFIED_PRECISION.md) for a worst-regret
target. A separate checker verifies that the reported limit is tight
and distinguishes an inclusive limit from an excluded endpoint.
For the 25-variable map and target 7, the largest symmetric error is
1/30 on y. Increasing it by 1/10000 raised the best regret to 7.001.

The [synthetic audit](precision_audit_results.json) matched 36 analytic
cases and 100 forward comparisons on 27 additional models. The wheel
test exercises both approval and rejection of a proposed sensor bound.
The scope remains one measurement and one switch. Field calibration
and external user validation remain open.

## 0.83 | Decisions with uncertain readings

[Bounded measurement error](CERTIFIED_MEASUREMENTS.md) can change both
the switching threshold and which input is worth observing. On the
25-variable model, adding an error bound of 0.1 in each direction for x
changes the recommended input from x to y. An interval report triggers a
conditional decision. A missing reading uses a fixed fallback or abstains.

The [synthetic audit](measurement_audit_results.json) matched 36 analytic
cases and 54 exhaustive interval comparisons, including 19 abstentions.
It also checked 2,789 sampled reports. The zero-error example reproduces
the 0.82 proof byte for byte. External trials and calibration on real
instruments remain open.

## 0.82 | Adaptive decision policies

[Observe one input](CERTIFIED_ADAPTIVE.md) and route to one of two
allocations. Search includes continuous thresholds and both assignments
of equality. A detached checker proves optimality and can apply the rule.
The 25-variable example reduces worst regret from 10 to 6 by observing x.

The [synthetic audit](adaptive_audit_results.json) matched 24 closed-form
families. On 27 additional cases it compared fixed baselines and tested
820 individual decisions against exhaustive allocation scores. The
installed wheel runs the new workflow alongside earlier proof formats.
Inputs are observed exactly. External user trials remain open.

## 0.81 | Certified minimax regret

Choose a fixed allocation before two assumptions are resolved. The
[worked example](CERTIFIED_REGRET.md) cuts worst regret from 10 to 6
by selecting a compromise absent from every local winner label.
The detached checker verifies feasibility, the global upper bound,
attainment and a lower bound or exclusion for each frontier alternative.

An [exhaustive comparison](regret_audit_results.json) matched 27 synthetic
cases, including a strict boundary and ten cases without a common choice.
The installed wheel also checks the earlier 25-variable map. Existing
map and resilience formats remain unchanged. External use and scaling
to much larger frontiers remain untested.

## 0.80 | Certified decision resilience

Given a certified two-axis map and a starting point, find the least
weighted change needed to switch an allocation or change feasibility.
The proof distinguishes an attained minimum, an open threshold and an
unreachable target. The standalone checker uses exact inequalities
to rule out closer changes across the whole approved domain.

The [audit](resilience_audit_results.json) compares four queries with nine
fresh point solves. The [guide](CERTIFIED_RESILIENCE.md) explains both
distance measures.

## 0.79 | Certified two-parameter decision maps

Two independent parameters can change budget, scenario baselines and
minimum acceptable margins together. The solver partitions a square into
open polygon interiors, open segments and individual points. The checker
reconstructs every split and looks for any location where a competing
decision wins or the stated decision fails a requirement.

In the synthetic 25-variable example, two settings share a budget of 9.
The optimal worst-case margins are 33/4 and 6, with different allocations.
The full map has 13 distinct winners. See the [worked example](CERTIFIED_REGIONS.md)
for assumptions, reproducible commands and limits.

## 0.78 | Certified continuous sensitivity envelopes

An approved affine family binds the full interval of budgets, scenario
baselines and floors. A single maximum-budget junction certificate
covers every possible family optimum. A balanced tournament merges
piecewise affine maximin envelopes; exact crossings separate open
intervals from singleton points with strict feasibility and deterministic
tie-breaking. The independent verifier uses inequality intersections
to reject any feasible rival that could beat the stated decision at
any parameter value, without importing the solver. A 25-variable
synthetic model produces nine knots and eight distinct optimal decisions.
See [the sensitivity guide](CERTIFIED_SENSITIVITY.md) and
[the audit](sensitivity_audit_results.json). One shared affine parameter,
fixed weights, effects, costs and resource rows; no claim of general
multi-parametric optimization.

## 0.77 | Certified incremental proof repair

Two independently trusted model digests anchor an incremental junction
certificate. Exact conditioned row and objective dependencies determine
whether each previous context can be reused. Changed contexts are rebuilt;
identical semantic frontier messages stop downstream invalidation. The
independent checker reconstructs and validates the entire ordinary new
certificate, including global robust feasibility, ranking and tie breaks.
Local proof reuse is not a claim of end-to-end runtime acceleration.
See [repair audit](repair_audit_results.json) for measured logical reuse
and [the repair guide](CERTIFIED_REPAIR.md) for trust and resource limits.

## 0.76 | Certified hierarchical junction-tree reasoning

A bounded elimination heuristic constructs a tree decomposition via
clique fill-in. The independent checker reconstructs each bag, exact
original-row ownership, running-intersection dependency and disjoint
subtree variable set. Each bag delivers a verified frontier message
for every assignment of its later-neighbour separator. Leaves retain
exact box proofs; internal nodes certify each own-variable branch,
child-message composition and completion-safe frontier union.
A virtual root merges the empty-context messages and checks the
global robust conditions and tie-breaks. A 25-variable connected
triangle chain uses width two and multiple hierarchical levels;
a 32-variable extension tests large monotone integer leaves.
100 exhaustive reference comparisons check exactness. This is a
bounded serial heuristic, not optimal treewidth discovery.

## 0.75 | Certified separator-based reasoning

A bounded deterministic separator heuristic detects shared decisions
whose removal fragments an explicit resource support graph. Every
boundary assignment is checked, including exact boundary-only row
and budget exclusions. Residual signed rows are conditioned by
subtracting exact separator contributions. Conditional local frontier
proofs are keyed by the projection onto only the separator variables
actually present in that component's rows, enabling safe reuse
across boundary cases. The checker reconstructs every component,
projection, exclusion and composition; the final optimum is selected
across the complete boundary domain. A connected 24-variable model
becomes 11 two-variable components under a two-variable separator:
four boundary cases, 22 distinct local proofs and 33 context uses.
100 exhaustive reference comparisons test signed rows and global
optimality. The heuristic is bounded and does not promise a minimum
separator or distributed execution.

## 0.74 | Certified component decomposition and composition

The exact support graph of user resource rows isolates independent
components while retaining shared budgets and robust scenario margins
as global coupling interfaces. Each local frontier is certified by a
disjoint box cover using infeasible rows or a completion-safe dominance
witness. Each merge certifies every Cartesian pair of retained interface
points, either via a nonnegative-budget exclusion or a feasible
dominating output point. Dominance preserves zero-weight floors, the
maximin/expectation/cost ordering and globally sorted quantity tie-breaks.
The final frontier proves the global optimum or infeasibility. The
checker independently reconstructs components and every merge. The
24-variable allocation fixture and a larger 32-variable model exercise
composition; 96 generated small reference comparisons verify exactness.
Frontiers are capped and this engine does not supply irreducible cores.

## 0.73 | Certified multi-constraint reasoning

Exact lattice normalization, positive rational row combinations,
Chvatal-Gomory half-sum rounding, and signed variable elimination
produce a bounded DAG of derived integer inequalities. The independent
checker recomputes each row, propagates transitive original-row
dependencies, and checks all range-pruning and objective-bound evidence.
Cuts are admitted during conflict minimization only when every
supporting original row remains active. A three-row triangle aggregate
and a nested zero-row contradiction prove infeasibility at the root
even with six free quantities of one million units. The same proof
includes an exact feasible witness for removing each of four core rows.
64 generated small signed models compare exact optima, cut validity
and irreducible conflicts with exhaustive enumeration. The cut
heuristic is bounded and deterministic but does not guarantee a
smaller or faster proof on every model.

## 0.72 | Proof-producing constraint intelligence

Exact signed interval propagation eliminates infeasible quantity ranges
before splitting. Scenario floors and strict positivity become explicit
inequalities. Each tightening is independently reconstructed from its
row and prior box, with the discarded disjoint region counted in the
coverage proof. Infeasible models identify a deletion-minimal subset
of constraints: the checker verifies a complete infeasibility proof
and a feasible witness for removing each individual core row. A
2,000,002-assignment contradiction identifies three necessary rows:
budget, activation and strict demand. The 0.71 synthetic optimization
case drops from 191 to 79 proof nodes, with the same certified winner.
The new engine shares the approved integer model and exact relaxation
kernel, preserves prior certificates, and uses a cumulative node budget
across optimization and core reduction. 64 randomized reference cases
compare exact optima and check each infeasibility core exhaustively.
A deletion-minimal core is not necessarily the smallest or only core.

## 0.71 | Certified bounded-integer decisions

The new independent range checker and exact branch-and-bound search
extend approved additive binary choices to bounded whole-number
quantities, including signed linear min/max resource constraints.
A resource-minimizing corner makes each row a fractional-knapsack
relaxation over signed coordinate movements. Taking the tightest
single-row and box bounds gives sound rational objective bounds.
The proof partitions integer boxes by explicit midpoint splits,
checks every terminal region and checks the exact winning allocation.
A synthetic 13-variable resource model covers 6,276,856,753,442
assignments in 191 proof nodes, with only two explicit leaves; 64
small randomized models are compared against independent exhaustive
enumeration, including signed coefficients and infeasible instances.
This is bounded integer optimization, not general continuous MILP
or nonlinear optimization; resource limits fail closed.

## 0.70 | Scalable certified binary optimization

An independently approved exact additive model permits up to 48 binary
choices, sixteen weighted robust scenarios, nonnegative costs, budget
and all-world floor/strict-truth constraints. A proof-producing
branch-and-bound solver uses rational fractional-knapsack relaxations
for scenario margins and weighted expected margin, lower bounds on
cost and mask, and deterministic lexicographic maximin selection.
Terminal witnesses form a complete disjoint prefix partition of the
binary cube. An independent checker, which does not import the
solver/interpreter, checks the incumbent and validates every prune or
explicit leaf plus complete partition coverage. It can accept a
different valid proof without reproducing search order. A 32-choice
synthetic example covers over four billion assignments in 65 proof
nodes; a 48-choice test and 24 small exhaustive reference comparisons
check correctness, and forged bounds or omitted regions are refused.
The model assumes explicitly approved additive coefficients, not
arbitrary nonlinear program effects; worst-case search remains
exponential and exhaustion of a resource limit produces no proof.
Next: certified mixed-integer decision constraints and strengthened
relaxations while preserving independent proof checking.

## 0.69 | Certified robust decision synthesis

An independently approved decision policy binds the exact factorial
experiment manifest, partitions its factors into controllable choices
and uncertain states, fixes nonnegative incremental costs, exact
scenario weights, budget and all-world margin/truth constraints and an
ordered lexicographic selection objective. The solver independently
reconstructs and verifies the experiment before enumerating every
control subset under every uncertainty subset. Rational worst-case
and weighted margins, budget-constrained per-state oracle regret,
explicit infeasibility witnesses, exact Pareto dominance, objective
ties and deterministic optimal selection are recorded in a canonical
decision certificate. Zero-weight states still participate in robust
constraints and worst-case metrics. An empty feasible set produces
a verifiable infeasibility result instead of an invented solution.
The separate verifier regenerates the complete result without the
interpreter or incremental cache. The synthetic eight-scenario
example distinguishes maximum worst-case performance from maximum
weighted performance. These are optima within the explicitly
approved finite decision space, not real-world recommendations or
arbitrary continuous optimization.
Next: scalable exact decision synthesis with certified search bounds
and proof witnesses for pruning, while preserving exhaustive parity.

## 0.68 | Certified factorial counterfactual reasoning

Two approved endpoint workflow snapshots with matching topology and
global limits define a partition of changed program/data assets and
stage contracts into at most four explicitly named factors. Sealing
constructs every exact hybrid plan and binds all of their SHA-256
hashes to one independently approved experiment manifest. The selected
stage and measure must retain the same comparison identity throughout.
Each scenario runs through the guarded certified workflow engine; a
failed scenario prevents release of any experiment certificate. A
separate checker independently reconstructs every scenario package
and the whole certificate without importing the interpreter or cache.
Exact rational signed margins support exhaustive subset interaction
effects, Shapley allocation, inclusion-minimal truth-flipping factor
sets and every truth-transition edge. A synthetic two-factor example
shows a reversal only when both changes are present; a four-factor
test evaluates all sixteen combinations, including neutral policies.
These are controlled computations over approved bytes, not evidence
of causal identification in the real world or runtime attestation.
Next: certified robust decision synthesis with explicitly bounded
candidate decisions and scenario-wise feasibility constraints.

## 0.67 | Certified change intelligence

Two separately approved certified workflow packages are independently
reconstructed before any difference is calculated. A canonical change
certificate binds both plan/package hashes, external asset and limit
differences, exact stage-level JSON Pointer changes to source, input,
recipe, lineage, policy, query, checks and statistical results. It
reports direct parent claim fingerprints and whether identical
evaluation inputs would qualify for the 0.66 cache, without claiming
a worker actually ran or was reused. Shared comparable measures have
exact rational after-minus-before differences, group count changes and
truth transitions. A changed group, field, target, reference or
operator disables arithmetic comparison of the questions. Trial
minima are compared only for identical insertion scenarios; null is
not silently converted to zero. Added and removed stages are explicit.
An independent verifier reconstructs both old and new DAGs and the
entire certificate without loading the interpreter. Tests reject
forged differences and stale approvals. The feature explains observed
structural and numerical changes, not causal attribution.
Next: bounded, explicitly approved counterfactual revision experiments
that isolate interacting source/data/policy changes.

## 0.66 | Incremental certified computation

A session keeps only the last completed generation of exact stage
evaluations. A new independently approved plan re-materialises each
input in topological order. Identical source bytes, exact CSV bytes and
normalised contracts permit reuse of both the guarded execution and
independent comparison result; a changed parent claim alone need not
invalidate a downstream computation if the CSV has not changed.
Lineage and plan hashes are always refreshed. New or changed stages
execute and independently recompute; interrupted/rejected revisions
leave the prior generation untouched. The existing verifier reconstructs
the entire package and checks byte equality, regardless of cache use.
The recorded audit includes no-change, early-cutoff and propagating
changes, and cold recomputation parity. This is a bounded process-local
cache, not durable or remotely attestable execution.
Next: independently verifiable revision diffs and impact explanations
that distinguish claim changes from dataflow and policy changes.

## 0.65 | Certified multi-stage analytical workflows

An independently approved exact DAG binds source and external asset
bytes, deterministic CSV handoff recipes and stage contracts. Each
comparison is independently reconstructed and checked against the guarded
interpreter's exact claim projection. Only independently reconstructed
claim fields can feed subsequent stages; ordered segments enable
deterministic fan-in. The verifier independently re-materialises every
handoff and recomputes each comparison without importing the interpreter.
Canonical whole-package equality rejects forged claims and lineage.
Input and output contracts, global deadlines and stage budgets are
enforced during execution; no partial package is released. The
three-stage fixture verifies an actual two-parent merge and repeatable
package bytes. This certified subset supports independently replayable
simple CSV comparisons, not arbitrary pipelines, privacy protection,
execution attestation or proof of resource usage.
Next: incremental certified workflow recomputation with content-addressed
stage dependencies and exact invalidation semantics.

## 0.64 | Machine-checkable execution contracts

Compose exact manifest-bound preconditions, resource ceilings and report
postconditions. The trusted operator independently approves the sealed
contract hash; the parent validates input schemas and relationships
before spawning the worker. The worker revalidates exact limits and
inputs, executes through the capability namespace and checks release
conditions before committing a report. The parent reevaluates
postconditions and verifies the deterministic contract receipt. Typed
CSV schemas, unique composite keys and cross-file foreign keys are
supported, along with exact rational report ordering and strict JSON
Pointers. Conjunction combines compatible rule IDs and intersects
budgets; conflicting IDs reject. All failures suppress the report and
receipts. Reproducible fixtures verify exact report parity and refusals.
Contracts express explicit conditions, not inferred correctness,
privacy protection, OS containment or remote attestation.
Next: composable certified analysis workflows with explicit stage
dependencies and independently replayable handoffs.

## 0.63 | Exact capability manifests and guarded input mediation

A canonical trusted manifest binds the exact program, explicitly granted
CSV/module bytes, permissions and static dependency graph. A trusted
operator supplies an independently retained SHA-256; the parent verifies
exact bindings before staging and a single guarded worker independently
checks the graph including transitive pure modules. The runtime only
receives an immutable byte snapshot; no source-selected ambient
directory or filename fallback is available. Completed outcomes include
a read receipt tied to the manifest and original report; interrupted
and denied outcomes contain neither. An explicit fixture audit compares
ordinary and capability-scoped report bytes and records read counts.
Adversarial tests cover path aliases, missing/extra grants, stale bytes,
forged graphs, shared modules, cycles, impure modules, malformed grants,
report tampering and cancellation. This is language-level mediation,
not OS sandboxing, disclosure prevention or cryptographic attestation.
Next: composable, machine-checkable data contracts and preflight
execution requirements for capability-restricted programs.

## 0.62 | Resource-bounded guarded execution

A separate, single child process executes trusted local programs under a
monotonic deadline, cancellation and compact-report byte limits. Only a
successfully completed worker can commit a report. Every interrupted,
rejected or failed envelope is explicitly report-free. For CSV comparison,
within/explore and fixed-statistic insertion programs, a deterministic
logical-work ledger reserves observations, partition updates, distribution
entries, fingerprint parts, measures, search evaluations and subgroup
processing. Unsupported metering is rejected before data access; all
program modes can use the deadline and report-size limits.
Tests cover exact budget thresholds, repeated refusal, ignored groups,
large virtual trials, report size, source limit, real child kill/reap,
cancellation, failed workers and CLI exit codes. The reproducible guard
benchmark verifies canonical report equality and multiple interruption
boundaries. The guard is not a filesystem, network or memory sandbox;
limits cover explicit operations, not all CPU instructions or peak memory.
Next: capability-scoped inputs and explicit execution permission contracts.

## 0.61 | Shared exact rank index and measurable performance

A single cumulative-frequency rank index per comparison group serves every
percentile, endpoint, median and virtual insertion trial. The engine shares
its sorted frequencies with the existing evidence fingerprint and skips rank
allocation for mean/sum-only questions. Subgroups reuse independent local
indexes. Exact rational interpolation and first-failure semantics are retained.
A reproducible fresh-process benchmark over 20,000 rows and 31 measures
measured 8.67x median speedup for distinct-heavy groups and 1.23x for repeated
values; a mean/sum-only control was effectively unchanged. Every complete
canonical report matched the prior engine. Peak process memory increased
slightly on the distinct-heavy fixture. These synthetic timings are specific
to one Windows/Python environment, not a universal speed claim.
New randomized tests verify each percentile against explicit expanded
samples, including ties, negatives, large virtual insertions and subgroup
index counts. Next: resource-bounded execution and explicit interruption
semantics for computationally expensive analyses.

## 0.60 | Portable evidence interoperability checkpoint

One auto-select export interface preserves the six existing individual evidence
formats across CLI, Python, base R and the local playground. It rejects
unsupported programs rather than relabelling ordinary reports as evidence.
A bounded basename-only input snapshot makes original bytes consistent across
engine execution and independent replay. Memory verification uses the
independent checkers without invoking the interpreter; the common audit
projection preserves exact coverage, including the CSV-only source boundary.
The playground provides save/verify actions and examples for each format.
Tests compare exact bytes, stale/tampered inputs, module replay without disk,
HTTP isolation and an actual R runtime. The offline installed-wheel gate
checks all six formats from an isolated installation without site packages.
Collections and selective disclosure retain their independent CLI/API/R audit
routes. Member-level disclosure is not field anonymisation. Next: v0.61
performance observability and evidence reproducibility budgets.

## 0.59 | Salted selective disclosure and explicit partial verification

Commit a fully replayed collection to a domain-separated, salted Merkle root.
A private salt key enables deterministic disclosure of selected complete
member documents and required input anchors. Hidden member IDs, evidence and
input anchors are omitted; dependency IDs are opened only when all their
members are disclosed. A reviewer must supply an independently trusted root
and only the selected original inputs. Membership, disclosed claims and
opened dependencies are verified independently. The audit explicitly counts
withheld members without attesting their claims, and does not confuse unknown
dependencies with empty lists. Tests cover all tree sizes, forged paths,
resealed claims, wrong roots, missing inputs, isolated verification and
exclusive file creation. Member-level disclosure is not field redaction,
encryption, differential privacy or proof of hidden claims.
Next: v0.60 evidence interoperability and reproducible end-to-end audit gates.

## 0.58 | Detached multi-analysis evidence collections

Package verified comparison, removal and series evidence into a canonical,
portable collection. The collection stores evidence bytes and logical input
IDs, never local paths, full source files or raw CSV. It independently replays
every member, validates a declared acyclic dependency graph, enforces exact
shared program/CSV/module fingerprints and reports coverage per member.
Embedded CSV evidence and nested collections are rejected. Tests exercise
resealed tampering, stale inputs, dependency cycles, relocated files, runtime
input changes, isolated verification and exclusive export.
Declared edges specify order, not proof of computational dataflow. Exact
evidence may still reveal sensitive information. Next: explicit redaction and
partial-verification semantics with measurable privacy boundaries.

## 0.57 | Independent statistical comparisons and unified audit routing

The new exact CSV comparison evidence reconstructs the source question,
counts, mean, sum, min, max, median and linearly interpolated percentiles.
It independently scans bounded insertion trials for the first failure,
including initial false claims, ties and reversals. Export rejects any
disagreement between the interpreter and independent checker. One
`kivrenza-audit` command recognises six evidence formats with explicit
coverage and input fingerprints, without silently treating older CSV-only
evidence as proof of the source program. Tests cover randomized small samples,
resealed forgeries, isolated verification and unsupported features.
Next: portable evidence collections and explicit privacy/replay boundaries.

## 0.56 | Portable, independently replayed series provenance

Export canonical evidence using `--provenance FILE` and independently check it
with a standalone stdlib-only verifier supplied with the original program and
modules. The format carries the precise selected window, expression closure,
means and signed coefficients, not floating point deviations. Replay checks
the bounded supported grammar and recomputes claims rather than trusting an
envelope digest. Tests exercise resealed tampering, nested module hashes,
guards, multi-stage transforms, standalone isolation and exclusive export.
This is not a signature or proof of authentic source data. Next: extend
portable evidence to broader models with explicit verification coverage.

## 0.55 | Source-expression provenance and exact uncertainty cancellation

`trace expressions` traverses just the selected source window, collects its
transitive scalar and pure-function definitions, and reports exact signed noise
coefficients for source expressions and displayed outputs. It does not rerun
calculations. Tests cover imported functions, shared-source cancellation,
selective source windows, composition and unchanged reports without tracing.
This is syntactic provenance under the declared Gaussian model, not causal
attribution or privacy-preserving release. Next: independently verify a
portable provenance report against the original program and module fingerprints.

## 0.54 | Targeted series provenance

Select one result with `show SERIES at POSITION` and explain only its
original input window. JSON, terminal and playground retain one-based source
positions. Full-series reports stay compatible. Module imports now use .kvz
only. Tests check exact arithmetic, repeated requests, hidden neighbouring
values and invalid positions. Selection is not anonymisation and does not
skip evaluation of unrelated values. Next: trace scalar-expression inputs.

## 0.53 | Series history

[History](HISTORY.md) records the assignments feeding a displayed series.
Inputs appear only on request. Tests cover overlapping windows, literal
series, ordering and exact arithmetic. Scalar assignments inside a series
expression remain outside the trace.

## 0.52 | Reusable series and nested explanations

[Changes](CHANGES.md) reuses growth rates in a second calculation. Tests
compare traced and ordinary calls, shared uncertainty, guards and pair
order. Traces cover the current function body, not prior assignments.
Next, connect saved series to their input history on demand.

## 0.51 | Kivrenza preview

[Two-input functions](GROWTH.md) share the existing evaluator, exact
arithmetic and requirements. A series supports consecutive pairs.
Explanations show the top-level function only. The compatibility checks
cover legacy modules, evidence and gallery programs. Next, trace nested calls.

## 0.50 | Shared removal plans

[Removal plans](REMOVAL_IR.md) drive execution for fixed and paired
challenges. Short and expanded forms agree. Four saved evidence examples
are byte-identical. This scope excludes mixed edits and other program
families. Next, extend source diagnostics to the remaining grammar.

## 0.49 | Independent paired evidence

[Paired verification](PAIRED.md#standalone-verification) rebuilds visit means
and searches survivor sets without importing Kivrenza. The tests compare 1,458
synthetic configurations with exhaustive subsets and reject rehashed false
results. Earlier evidence formats use their existing checker. The package
does not authenticate the original analyst or prove the data are complete.
Next, review the language grammar and compatibility before changing names.

## 0.48 | Paired comparisons

[Follow matched people](PAIRED.md) gives each person equal weight and
removes both periods together. The synthetic example separates ties from
reversals. Exhaustive subsets cover 729 scenarios. The existing fixed-reference
syntax remains unchanged. Next, add independent paired evidence verification.

## 0.47 | Repeated observations

[Person-level challenges](PEOPLE.md) remove all target observations for each
selected ID. Synthetic tests compare both search and replay with exhaustive
subsets in both directions. Record challenges retain their earlier formats.
The reference stays fixed. Next, investigate paired comparisons where the
same IDs must be removed from both groups.

## 0.46 | Minimum retained target count

**Improvement.** [Retention](RETENTION.md) constrains strict removal
challenges in both forms. The standalone verifier independently applies
the rule. Existing version 1 evidence retains its encoding.

**Evidence.** 66 selected offline tests passed, including 6,480 exhaustive
comparisons. All 38 gallery programs ran. Editor fixtures passed.

**Limits.** The floor counts records. Repeated observations of an entity
are separate. Full regression remains pending after the telemetry warning.

**Next priority.** Define entity-level exclusions and test unequal
numbers of records per entity against exhaustive search.

## 0.45 | Originality review and independent SQL comparison

**Improvement.** [Review the evidence](ASSESSMENT.md) for product
positioning, naming risk and a concrete limitation of reversal analysis.

**Evidence.** All seven allowed removal sets were checked in SQLite.
62 selected offline tests passed and 37 gallery programs executed.

**Limits.** The comparison is synthetic. The broader regression suite
remains pending after the earlier telemetry warning.

**Next priority.** Minimum retained population in search and replay.

## 0.44 | Checked functions and nested imports

**Improvement.** [Requirements](FUNCTIONS.md#checked-functions) validate
arguments before arithmetic. Errors identify each call site and the
failing module. Reports fingerprint indirect dependencies.

**Evidence.** 60 selected offline tests passed including exact decimal
limits, uncertain arguments, duplicate dependency paths, cycles and
indirect file changes. All 36 gallery programs ran and the editor core
accepted the examples and bundled modules.

**Limits.** Requirements compare one certain parameter to a literal.
Imported names share a namespace. Full regression and live editor
validation remain open.

**Next priority.** Assess the language against related work before
claiming originality or freezing syntax.

## 0.43 | Explain measure errors

**Improvement.** [Four diagnostics](DIAGNOSTICS.md) identify invalid
measure lists. The editor offers a local replacement for unambiguous
suggestions and leaves the choice to the user.

**Evidence.** 48 selected offline Python tests passed. The interpreter
and editor agreed on 18 shared cases. A simulated VS Code API checked
the edit range and all 35 examples passed editor analysis.

**Limits.** This covers ask measures only. Live editor validation, full
regression and earlier planner benchmarks remain open.

**Next priority.** Review existing define and import behaviour and improve
how reusable modules report errors at their source.

## 0.42 | Turn a question into a challenge

**Improvement.** [One more line](SHORT.md) turns a direct comparison
into a named removal challenge. The CLI can expand its assumptions.

**Evidence.** The four-line example matched the explicit report except
for its source hash and produced identical evidence bytes. 46 selected
offline Python tests passed. The editor and interpreter passed eight
shared cases. All 35 examples ran during formatting checks.

**Limits.** One strict mean comparison only. Full regression and planner
benchmarks remain outstanding after the earlier telemetry warning.

**Next priority.** Improve diagnostics for common mistakes using shared
editor and runtime examples.

## 0.41 | Source inspection and syntax review

**Improvement.** [One source entry point](SYNTAX-REVIEW.md) recognises
claims and questions for runtime and adapters. Inspect source without
opening inputs or resolving imports.

**Evidence.** 42 isolated checks passed, including 17 archived report
hashes, formatting equivalence across 34 examples and byte-for-byte
compatibility with the 0.40 reversal evidence package.

**Limits.** Inspection is structural. Full regression and planner
benchmarks remain outstanding after the 0.38 telemetry warning.

**Next priority.** Shared language fixtures for questions, claims and
tables, including agreement with editor diagnostics.

## 0.40 | Portable reversal evidence

**Improvement.** A [standalone checker](EVIDENCE.md) re-evaluates strict
mean reversals from a versioned package and original CSV. Embedding the
CSV requires explicit opt-in.

**Evidence.** The standalone CLI verified the synthetic example. All 31
selected isolated tests passed, including 1,620 comparisons of the two
algorithms, altered results with regenerated checksums and changed inputs.
All 34 gallery programs ran in the isolated interpreter.

**Limits.** Evidence may disclose individual values. Verification cannot
establish provenance without trusted external information. Full regression
and planner verification remain open after the 0.38 telemetry warning.

**Next priority.** Review the language grammar and compatibility against
the 1.0 roadmap, and resolve outstanding verification gaps.

## 0.39 | Replayable strict reversals

**Improvement.** [Reversal](REVERSAL.md) identifies a minimum set of
target records and replays their removal on a copy. Ties are distinct.

**Evidence.** The search matched exhaustive enumeration for 10,242
small comparisons and budgets. 25 isolated tests passed including
stale-input and tampered-report checks. 34 gallery programs executed.

**Limits.** Only removal-only strict mean comparisons are supported
in this mode. Full regression and planner verification remain open
following the 0.38 telemetry warning.

**Next priority.** Independent evidence replay and privacy controls.

## 0.38 | Multi-column planner preview

**Improvement.** The planner shares group counts across fields and
explains decisions. A small-file heuristic addresses startup overhead.

**Evidence.** 33 playground examples and editor checks ran. Fifteen
isolated tests passed with third-party packages disabled. The earlier
benchmark showed regressions on small files. The revised benchmark and
full suite remain unverified after an external telemetry warning.
Keep this branch experimental pending review.

**Next priority.** Resolve verification gaps and follow the proposed
[roadmap](ROADMAP.md) toward replayable challenges.

## 0.37 | Adaptive vector batches

**Improvement.** [Bounded batches](BATCHES.md) select optional NumPy
for suitable sums and means. Unsafe ranges use exact scalar arithmetic.

**Evidence.** A million-row run matched the full scalar report. Elapsed
time fell from 8.669 to 4.160 seconds. 231 tests passed, three skipped
and 32 playground examples ran.

**Limits.** Peak process memory rose during the adaptive run. The
benchmark used one process and a fixed run order. Only direct single-field
sums and means with compact output qualify.

**Next priority.** Measure crossover points in fresh processes with
varied group counts and alternate run order before widening eligibility.

## 0.36 | Exact decimal aggregation

**Improvement.** [Mixed decimal precision](PRECISION.md) now uses
scaled integers for common streaming inputs and exact fractions for
other supported values.

**Evidence.** A 100,000-row comparison matched full v0.35 reports and
reduced median runtime from 1.976 to 0.774 seconds. The suite had
225 passes and three skips. All 32 gallery examples ran.

**Limits.** The faster NumPy benchmark assumes bounded two-place amounts
and holds all rows in memory. It remains experimental.

**Next priority.** Test bounded batches with overflow detection and
automatic fallback to exact arithmetic.

## 0.35 | Execution profiling and integer aggregation

**Improvement.** [Profile execution](PERFORMANCE.md) with live phase
events, measured costs and recommendations. Integer summaries skip
unnecessary fraction construction.

**Evidence.** The integer benchmark matched Python, SQLite and R.
Replacing the 0.34 streaming implementation reduced median runtime
from 1.529 to 0.515 seconds. 221 tests passed, three skipped and
31 gallery examples ran.

**Limits.** SQLite size measures logical pages. Process peak includes
startup. Buffered plans have no detailed phase breakdown.

**Next priority.** Measure decimal-heavy workloads and test exact
fixed-scale accumulation against the existing fraction engine.

## 0.34 | Adaptive duplicate checks

**Improvement.** [Streaming uniqueness](INDEXING.md) can move key counts
to temporary SQLite. The CLI and Python interface share a threshold.

**Evidence.** Full reports matched across two million-row runs. The
in-memory run took 35.115 seconds and automatic migration took 49.960.
217 tests passed, three skipped and 31 playground examples ran.

**Limits.** The threshold covers estimated key storage only. Disk storage
can contain original keys. Migration adds runtime.

**Next priority.** Measure peak process memory and temporary disk use
across workloads with varied key lengths and rejection rates.

## 0.33 | Streaming validation and group coverage

**Improvement.** [Impact](IMPACT.md) shows which groups lost all their
records. Eligible contracts stream in one pass or two for unique keys.

**Evidence.** Checked 100,000 synthetic records, rejected both distant
duplicates and matched the previous typed example. The suite passed
213 tests with three skips. All 31 gallery examples ran.

**Limits.** Exact key counts and detailed failures can grow with the file.
Two passes cost time. Impact counts cover direct grouping only.

**Next priority.** Offer disk-backed key counts for high-cardinality files
and benchmark them against the in-memory index.

## 0.32 | Typed input checks

**Improvement.** [Typed contracts](TYPED.md) validate money, integer,
date and email formats. Optional advice points to checks at the source.

**Evidence.** Eight violations on four of six orders left two accepted
records worth 12.60. The original file remained byte-identical.
209 Python tests passed, three skipped and 30 gallery examples ran.

**Limits.** Suggestions are fixed guidance. Email checks cover a subset
of addresses. Contracts still buffer input.

**Next priority.** Stream row-local validation and report when uniqueness
requires additional storage.

## 0.31 | Python, R and SQL table exchange

**What improved.** [One grouped program](INTEROP.md) accepts Python
rows, a query cursor or an R data frame. The table export preserves
exact fractions and the order of tied groups.

**Evidence.** Two accounts tie at 3/10 with different counts. SQLite
and R integer-cent calculations independently checked totals. Python
also tested precision beyond binary floating point and empty headers.

**Compatibility.** 206 Python tests passed and three skipped. The R
bridge, editor tests and 29 installed gallery examples passed.

**Limits.** Inputs use temporary disk storage. Missing values and
empty strings converge. Only SQLite was exercised for the cursor adapter.

**Next priority.** Add typed input contracts to catch ambiguous missing
values and incompatible columns before summarising.

## 0.30 | Streaming grouped calculations

**What improved.** [Grouped summaries](SCALING.md) can process larger CSVs
in one pass. Users can preview the plan and choose between record numbers
and counts. Both paths now parse unsigned integer fields more quickly.

**Evidence.** The synthetic 10,000-row report matched 0.29 exactly while
peak traced allocations fell from 5.611 to 0.427 MiB. At 100,000 rows,
count mode used 0.304 MiB across ten groups. The new buffered path was
fastest for the small input.

**Compatibility.** 201 tests passed and three skipped. The installed wheel
ran 28 examples. Checks covered R, the editor and switching evidence
modes in the local playground.

**Limits.** Memory grows with group cardinality. Median and multi-input
plans remain buffered. Wider datasets need further testing.

**Next priority.** Compare results across Python, R and SQL using shared
fixtures for missing values, decimal precision and group ordering.

## 0.29 | Data profiling

**What improved.** Before selecting a validation strategy, users can now
[inspect incoming data](PROFILE.md), locate calendar gaps and duplicates,
and see whether flagged records change a correlation. Profile reports
omit the raw row table. The check does not modify the input.

**Evidence.** In the 12-row fictional sample, 59 of 60 cells were populated.
The visits and orders correlation changed from -0.343 to +1.000 without
one deliberately extreme row. The implementation matched Python's
statistics.correlation to 12 decimal places in 50 generated cases.

**Compatibility.** The installed package ran all 27 examples. The suite
had 195 passes and three optional skips. Browser checks covered the
column selector, sign reversal warning and disabling anomaly detection.

**Limits.** Type inference is heuristic. Relationships cover up to 12
numeric fields and use complete pairs. A flagged value needs review.
Calendar gaps assume consecutive periods.

**Next priority.** Benchmark memory and runtime as row and column counts
grow. Preserve exact results and row references when optimising.

## 0.28 | Validation by customer and time

**What improved.** Users can now hold out entire groups or later dates,
leave gaps for delayed outcomes and inspect test error by period. See
[validation examples](VALIDATION.md).

**Evidence.** The same 960 fictional records and two predictors produced
the following results. All three runs selected logistic regression.

| Split | Test rows | Accuracy | Test Brier error |
| --- | ---: | ---: | ---: |
| Automatic | 194 | 73.71% | 0.17769 |
| Unseen customers | 192 | 73.96% | 0.18040 |
| Later months | 240 | 69.58% | 0.20224 |

These are different test sets. Selecting the highest score would miss
the purpose of the exercise. The later split revealed a December
overprediction of about 24.7 percentage points.

**Compatibility.** The installed package ran all 26 examples. 187 tests
passed and three optional integrations were skipped. Reversing test labels
did not alter model selection or fitted parameters in either new mode.
Changing labels in the excluded periods left the learning report unchanged.

**Limits.** Neither mode combines entity separation and future testing.
The period gap assumes the user knows the label delay. The model still
requires numeric predictors and a binary target.

**Next priority.** Profile data before analysis. Report missing values,
duplicate identifiers, date gaps and changes in distributions, with
source examples and explicit limits on what can be inferred.

## 0.27 | Binary classification

**What improved.** The previous milestone compared monthly forecasting
methods. This version brings separate training, model selection and testing
to binary classification. Users can inspect individual predictions and
compare estimated probabilities with observed frequencies.

**Evidence.** On 600 synthetic examples the selected model reduced held-out
Brier error from 0.23191 for the constant predictor to 0.12926. It made
22 errors on 119 test records. In the lowest probability band it predicted
11.2% on average, but only 1 of 41 records had the event.

**Compatibility.** The installed package ran all 24 examples. The suite
passed 178 tests with three optional integrations skipped. Tests cover
earlier syntax, single-record explanations, altered reports, identical
predictor rows and changes to held-out labels.

**Limits.** The sample was generated using logistic probabilities. Its
performance cannot establish real-world accuracy or general model superiority.
The split does not account for time or repeated subjects with changing values.

**Next priority.** Add explicit group and time splits. Measure how much
scores change when testing on unseen entities and later periods. Keep
preprocessing, selection and evaluation separated in each split.
