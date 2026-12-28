# Certified robust decision synthesis (0.69)

A [certified counterfactual experiment](CERTIFIED_COUNTERFACTUALS.md)
evaluates every explicitly approved combination of changes. A robust
decision policy distinguishes changes the operator can choose from
uncertain conditions they cannot choose. Kivrenza then independently
reconstructs the experiment, checks all-world feasibility and
establishes the finite-space optimality of each permitted objective.

For larger explicitly additive binary decision models, see [scalable certified optimization (0.70)](CERTIFIED_OPTIMIZATION.md). Unlike the factorial evidence model, the new solver treats approved additive coefficients as assumptions.

## Worked example

    python decision_audit.py

The [synthetic fixture](decision_example.py) uses two controllable
changes (adaptation and reserve buffer) and one uncertainty (demand).
It computes eight exact scenarios; a positive margin means the
selected analytical comparison holds. The normal and high-demand
weights are 3/4 and 1/4, the incremental cost budget is 3 and the
required minimum margin is 1.

| Choice | Normal margin | High-demand margin | Cost | Worst margin | Weighted margin | Feasible? |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Neither | 2 | 8 | 0 | 2 | 7/2 | Yes |
| Adapt | 6 | -2 | 1 | -2 | 4 | No |
| Buffer | 6 | 12 | 2 | 6 | 15/2 | Yes |
| Both | 10 | 2 | 3 | 2 | 8 | Yes |

Maximin selects Buffer, whose worst margin is 6. Expected-value-first
selection chooses Both, with weighted margin 8. Adapt fails the
minimum margin and strict truth conditions in high demand. Neither,
Buffer and Both are on the Pareto frontier: each has a distinct
cost/performance trade-off. This is a synthetic illustration of
objective choice, not a recommendation for an actual intervention.

## Policy and Python API

```python
from kvz_decision import seal_decision, synthesize_decision, verify_decision

spec = {
    "decisions": ["adapt", "buffer"],
    "uncertainties": ["demand"],
    "costs": {"adapt": "1", "buffer": "2"},
    "weights": [
        {"enabled": [], "weight": "3/4"},
        {"enabled": ["demand"], "weight": "1/4"}
    ],
    "constraints": {
        "max_cost": "3", "min_margin": "1", "require_holds": True
    },
    "objectives": ["maximin", "minimax_regret", "expected_margin", "min_cost"],
    "limits": {"timeout_ms": 120000, "max_certificate_bytes": 100000}
}
policy = seal_decision(experiment_approval, spec)

# Retain the separately approved policy hash in trusted configuration.
certificate = synthesize_decision(
    policy, experiment_approval, experiment_certificate, before, after,
    trusted_sha256=operator_approved_hash
)
checked = verify_decision(
    certificate, policy, experiment_approval, experiment_certificate,
    before, after, trusted_sha256=operator_approved_hash
)
assert checked["verified"]
```

The before and after endpoints are the exact `Endpoint` objects
used in the approved experiment. A decision policy binds the
experiment approval hash, not an unverified set of user-reported
scores. The experiment certificate is independently reconstructed
before synthesis. Sealing only constructs a policy for review;
the trusted approval hash must be supplied independently.

## CLI

Use `kivrenza-decision` (installed) or `python kvz_decision.py`.
After producing the approved factorial experiment and certificate:

    kivrenza-decision seal experiment-approval.json decision-spec.json --out decision-policy.json

Run:

    kivrenza-decision run decision-policy.json experiment-approval.json experiment-certificate.json --trust-sha256 APPROVED_POLICY_HASH --before-plan old.plan --after-plan new.plan --before-bind data.csv=old.csv --after-bind data.csv=new.csv --out decision-certificate.json

The line above illustrates the command shape; supply **all** required
before/after program and data bindings with repeated `--before-bind`
and `--after-bind` arguments. Verify with the same inputs, replacing
`run` with `verify` and `--out decision-certificate.json` with the
positional certificate path. See command `--help` for full syntax.
Existing output files are never overwritten.

## Finite decision space and constraints

The controllable and uncertain factor sets must both be nonempty,
disjoint, and cover the factorial experiment's factor IDs exactly.
The experiment supports at most four binary factors (16 combinations),
so a decision policy has at most eight candidates and eight uncertainty
states, with at most sixteen total candidate/state pairs. Bit positions
retain the canonical factor order in the experiment approval.

Each decision's cost is the sum of the explicit incremental costs of
its enabled controllable factors. Every uncertainty combination,
including the empty combination, has one approved nonnegative exact
weight; weights sum to one. Weights may represent correlated joint
states, but the engine does not estimate their probabilities. A zero
weight does **not** remove the state from worst-case metrics or
feasibility checks.

A candidate is feasible precisely when its cost does not exceed the
approved budget and its exact signed margin meets the approved floor
in every uncertainty state. If strict truth is required, every state
must also satisfy the selected comparison; a zero margin is a tie
and not true. Violations record the exact cost/floor and concrete
uncertainty mask where applicable. If no candidate is feasible, the
certificate states infeasible, has no selected mask and provides all
failure witnesses. No recommendation is invented.

## Exact objectives, regret and dominance

All numbers are bounded exact rational strings (plain decimal strings
are accepted and normalised); binary floating-point values are refused.
For a candidate d with margin v(d,u) for each uncertainty state u:

* Maximin: maximize min over u of v(d,u).
* Expected margin: maximize the approved weighted sum of v(d,u).
* Minimax regret: minimize the largest difference between a per-state
  budget-eligible oracle's best margin and v(d,u).
* Min cost: minimize the sum of incremental factor costs.

The per-state oracle includes **all budget-eligible choices**, even
if they fail robust margin/strict-truth constraints in some states.
It is a benchmark, not an assertion that the operator can observe
uncertainty before acting. Over-budget choices have null regret,
rather than a misleading negative regret against that oracle; they
are always infeasible. The certificate lists the oracle margin and
all tying oracle masks for each uncertainty state.

The operator orders one to four distinct objectives lexicographically;
the first differing criterion establishes why one feasible candidate
ranks above another. Exact ties are all recorded and the lowest
canonical decision mask is the deterministic representative, not a
strictly better solution. Pareto dominance is separately checked over
all four metrics: no worse on each and strictly better on at least
one. Only feasible candidates participate in the Pareto frontier;
all exact dominator masks are reported per feasible candidate.

## Independent verification

A `kivrenza.robust-decision-plan/1` policy binds the experiment
manifest and the exact normalised decision specification. Synthesis
independently verifies the underlying `kivrenza.counterfactual-certificate/1`
using the existing independent workflow verifier, then enumerates all
candidates and states. The canonical `kivrenza.robust-decision-certificate/1`
binds both approvals, the underlying experiment certificate hash,
target/query, candidate results, uncertainty oracles, feasibility
witnesses, exact metrics, ranking, optimum masks, selected mask and
Pareto frontier.

Verification reconstructs the complete result, including every
scenario, without invoking the interpreter or cache, and compares
the exact canonical bytes. Forged margins, costs, regret, dominance,
omitted candidates, missing violations or an altered selected mask
cannot be validated by rehashing a fabricated certificate. Both
underlying experiment bounds remain active, plus a cooperative
decision deadline (maximum 600 seconds) and certificate size bound
(maximum 8 MiB). Cancellation or invalid evidence releases no
certificate; an honestly infeasible finite problem is a valid
certified result.

This is exact optimality over the approved bounded model, not a
general continuous optimizer, causal inference mechanism, safety
guarantee or runtime execution attestation. Costs, uncertainties,
weights, objectives and margin semantics are operator choices;
they must be independently justified for the real application.

## Reproduction

    python -m unittest test_decision -v
    python decision_audit.py --output results.json

The [recorded audit](decision_audit_results.json) reports exact
margin and regret for every candidate/state pair, the robust and
expected-value selections, an infeasible policy and a fresh-process
verification that does not import the interpreter.
