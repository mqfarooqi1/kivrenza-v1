# Certified factorial counterfactual reasoning (0.68)

A [certified revision](CERTIFIED_REVISIONS.md) establishes what changed
between two approved workflows. A factorial counterfactual experiment
asks what would happen if individual changes, and combinations of
changes, were applied to the original workflow. The experiment
certifies every approved hybrid, isolates interactions and proves
which subsets flip the selected comparison.

For choosing among controllable factor combinations under all uncertain factor combinations, see [certified robust decision synthesis (0.69)](CERTIFIED_DECISIONS.md).

## Working example

    python counterfactual_audit.py

The [synthetic fixture](counterfactual_example.py) has two stages.
The original stage groups a two-column data set; the decision stage
compares the resulting group means. We change the data and independently
change which numeric column the original stage reads. Group A stays 10.

| Enabled changes | Group B value | Margin (A minus B) | B below A? |
| --- | ---: | ---: | --- |
| Neither | 6 | 4 | Yes |
| Data only | 8 | 2 | Yes |
| Program only | 8 | 2 | Yes |
| Both | 12 | -2 | No |

Individually each change reduces the margin by 2. Together the margin
falls by 6, not 4: there is a joint interaction of -2. The exact
Shapley allocation of this change is -3 to data and -3 to program.
The only inclusion-minimal flip set is both factors together.

The selected stage compares derived summaries rather than pooled raw
observations. These are intentionally constructed numerical examples
and not evidence of real-world causal relationships.

## Python API

```python
from kvz_counterfactual import Endpoint, seal_experiment, run_experiment, verify_experiment

before = Endpoint(old_approved_plan, old_exact_assets)
after = Endpoint(new_approved_plan, new_exact_assets)
spec = {
    "factors": [
        {"id": "data", "assets": ["data.csv"], "contracts": []},
        {"id": "program", "assets": ["source.kvz"], "contracts": []}
    ],
    "target": {"stage": "decision", "measure": "mean"},
    "limits": {"timeout_ms": 120000, "max_certificate_bytes": 100000}
}
approval = seal_experiment(before, after, spec)

# Review all hybrid plan hashes; retain the operator-approved manifest hash
# independently. Do not take authorization from an untrusted request.
certificate = run_experiment(approval, before, after,
                             trusted_sha256=operator_approved_hash)
verification = verify_experiment(certificate, approval, before, after,
                                 trusted_sha256=operator_approved_hash)
```

The installed `kivrenza-counterfactual` command, or
`python kvz_counterfactual.py`, supports `seal`, `run`, and `verify`.
Each uses `--before-plan`, `--after-plan`, repeated explicit
`--before-bind ALIAS=FILE` and `--after-bind ALIAS=FILE` arguments.
Seal additionally requires the specification JSON path and
`--out approval.json`. Run requires the approval JSON path,
`--trust-sha256 OPERATOR_APPROVED_HASH` and `--out certificate.json`.
Verify requires both approval and certificate paths and the separately
trusted approval hash. See each command's `--help` for exact syntax.
Outputs are exclusively created, not overwritten.

## Explicit hybrid approval

The endpoint workflows must have identical stage IDs, program asset
aliases, input recipes, asset aliases and global workflow limits. Exact
program/data asset bytes and normalised stage contracts may change.
Each changed asset alias and each changed stage contract belongs to
exactly one named, nonempty factor; multiple related changes can be
grouped as one factor. Unchanged, omitted, duplicate or overlapping
assignments are refused. There are one to four factors, hence two to
sixteen scenarios. Factors are sorted by ID; bit i of a scenario mask
enables the ith factor. Mask zero and the full mask exactly reproduce
the endpoint plans. No new asset alias or graph rewrite is silently
introduced.

Sealing builds and validates every hybrid plan, including its exact
asset hashes, stage contracts, recipes and limits. The canonical
`kivrenza.counterfactual-plan/1` manifest binds the two endpoint
plan hashes, factors, target, limits and every hybrid plan SHA-256.
The caller must separately approve this exact manifest. Execution
reconstructs and compares the entire manifest before running any
scenario. The selected comparison's group, field, target, reference
and operator must be identical across all hybrid scenarios; the same
measure must exist in each. Changes to upstream programs may affect
the selected stage through approved handoffs.

Every scenario must complete its stage preconditions and release
conditions. A failed hybrid is not silently omitted or assigned an
imputed margin. A failure, interruption, cancellation or certificate
limit violation prevents any experiment certificate from being
published. Execution can use the existing process-local incremental
engine internally, but actual reuse decisions are not part of the
certified result.

## Exact numerical attribution

The signed margin is reference minus target for a strict below
comparison, or target minus reference for strict above. Positive margin
means true; zero means a tie and therefore false. For each set S of
enabled factors, v(S) is this exact rational margin, obtained from the
independently checked result of the selected stage.

The subset interaction effect E(S) is defined for the empty set as
v(empty), and for a nonempty set as:

    E(S) = v(S) - sum(E(T) for every proper subset T of S)

Consequently every scenario value can be recovered by summing the
baseline and all interaction effects contained in that scenario.
The first-order terms represent changes in isolation; higher-order
terms capture nonadditivity for the declared factor grouping.

The Shapley allocation for factor i divides each containing
interaction effect equally among its members:

    phi(i) = sum(E(S) / |S| for each nonempty S containing i)

The allocations sum exactly to the full-minus-baseline margin
change. All arithmetic uses rational numbers, not floating point.
A factor may have zero allocation, a fractional allocation, or an
allocation with a sign different from a single isolated change.
Allocations depend on the declared factors, baseline, target and
approved scenario assumptions; grouping variables differently can
change the interpretation.

The checker enumerates all truth-flipping subsets relative to mask
zero and reports those having no proper truth-flipping subset.
These are **inclusion-minimal**, not necessarily all the same size.
Minimum flip size is separately reported (null if no flip exists).
All directed single-factor truth-transition edges are recorded, so
nonmonotonic behavior is not hidden even if the final conclusion
equals the baseline conclusion.

## Independent verification and limitations

The canonical `kivrenza.counterfactual-certificate/1` binds the
experiment manifest hash, query, every scenario plan and reconstructed
package/claim/input fingerprint, exact values and margins, all
effects, allocations and minimal sets. The verifier reconstructs all
scenario packages using the existing independent workflow checker
without loading the interpreter or the incremental cache. It then
recomputes all numerical evidence and compares the entire canonical
certificate. Omitted scenarios, forged effects, different
approvals/assets, reordered or noncanonical bytes are rejected.

Limits remain active per workflow. An additional cooperative
experiment deadline (maximum 600 seconds) and certificate bound (up
to 8 MiB) apply. Independent numerical verification does not prove
a worker actually executed or complied with runtime-only resource
budgets. Actual execution enforces guarded worker limits, so a
certificate that is mathematically reconstructable is not runtime
attestation. This is not an OS sandbox, privacy mechanism, or
causal-identification method. It explores controlled variations in
the approved computational model; validity of data definitions,
interventions and real-world causal assumptions remains the
analyst's responsibility. It supports the certified comparison
workflow subset and an explicitly bounded factor count, not
arbitrary programs or general combinatorial optimization.

## Reproduction

    python -m unittest test_counterfactual -v
    python counterfactual_audit.py --output results.json

The [recorded audit](counterfactual_audit_results.json) includes all
scenario fingerprints, exact interaction and Shapley values, the
minimal flip set, fresh-process verification without interpreter
import, and rejection of a forged interaction.
