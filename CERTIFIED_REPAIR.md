# Certified incremental proof repair (0.77)

A Kivrenza decision can have millions of possible assignments but a much
smaller [certified junction-tree proof](CERTIFIED_JUNCTIONS.md). When an
independently approved model changes, repair the previous proof instead of
deriving every conditional frontier again. The repaired proof remains a
complete ordinary junction certificate, not a less rigorous approximation.

## Run a successive model revision

The two examples differ only in the first triangle's upper bound:
1 becomes 11/10. Integer quantities make these bounds equivalent, but the
local certificate must still be re-established for the changed exact row.

    python -m kvz_junction seal junction.example.json --out old.plan.json
    python -m kvz_junction seal repair.example.json --out new.plan.json
    python -m kvz_junction solve old.plan.json --trust-sha256 OLD_HASH --out old.proof.json
    python -m kvz_repair old.plan.json old.proof.json new.plan.json --old-trust-sha256 OLD_HASH --trust-sha256 NEW_HASH --out delta.json
    python -m kvz_repair_verify old.plan.json old.proof.json new.plan.json delta.json --old-trust-sha256 OLD_HASH --trust-sha256 NEW_HASH --out-proof new.proof.json
    python -m kvz_junction_verify new.plan.json new.proof.json --trust-sha256 NEW_HASH

Replace OLD_HASH and NEW_HASH with separately inspected and approved
SHA-256 digests of the respective exact plan bytes. Do not get the trusted
hashes from the untrusted delta. Output paths are exclusive; reruns require
new paths. Installed commands are kivrenza-repair and
kivrenza-repair-verify. Both use the approved integer model and the existing
junction certificate format; no old program syntax changes.

The reconstructed new.proof.json can serve as the old proof for the next
approved revision. There is no need to trust a chain of delta reports.

## Dependency identity and early cutoff

A context is keyed by variable identity and its ordered boundary values.
The checker reconstructs both old and new elimination forests. A
dependency fingerprint records the exact:

- own domain, cost and scenario effects, ordered scenario identities
  and weights;
- subtree layout, separator identities, child identities and interfaces;
- owned signed rows, including original row IDs, own coefficients and
  right-hand sides shifted by the fixed separator assignment;
- internal budget and the branch exclusion or ordered child-message
  dependencies for each own-variable quantity.

For a semantic frontier message, hash its exact ordered quantity
vectors, variable and scenario identities, rational scenario effects,
cost and weighted expectation. No cached objective totals from an
untrusted proof determine those values: the checker recomputes them
from the appropriate approved model.

An unchanged dependency permits reuse of the exact previous proof entry.
A changed dependency forces re-derivation in the repair engine. A changed
child proof may yield the same semantic frontier. In this case the
parent's input has not changed and invalidation can stop at that
interface, even if the child's proof bytes differ. Root stages are
similarly keyed by their actual two frontier messages and global budget.
Global floors, strict positivity and baselines are evaluated on the
final frontier, so changing only those does not invalidate local proofs.

The deterministic engine tries the previous valid bounded ordering when
the variable set is unchanged. On structural changes it can compute a
new bounded order and match surviving contexts by names and dependency
identity. It does not guarantee a maximum-reuse ordering.

## Certificate and verification

The delta schema is kivrenza.junction-repair/1. It binds the old model
digest, old proof digest, new model digest, reconstructed new proof
digest and elimination permutation. Each bag/context and root stage has
one ordered action: reuse with a dependency fingerprint and exact source
entry digest, or replace with a full new entry. The complete coverage
and logical reuse counts are reconstructed, not trusted.

The standalone verifier does not import the repair engine, the junction
solver, or the interpreter. It validates the full old proof under the
old approved plan, recomputes the dependencies from both plans, checks
every action and reconstructs all required entries. It then checks the
whole new ordinary junction certificate against the new approved plan.
This final check validates every local proof, branch, merge and global
winner. Hash matching alone is not a substitute for mathematical proof.

The new plan's deadline applies to the full repair/check operation,
including old verification. The old proof must also satisfy its own
approved limits. The new logical work ceiling counts reused and rebuilt
records together, and the new byte ceiling applies to both delta and
reconstructed proof. Cancellation, malformed certificates and resource
limits fail closed; output is not written until checks succeed.

## Measured experiment and limitations

Run the synthetic audit:

    python -m repair_audit --output repair_audit_results.json

The [recorded audit](repair_audit_results.json) uses a 25-variable
triangle chain. It compares final-policy, redundant-rational-bound,
material-bound and budget edits against fresh exact solves, and calls
the independent checker in a separate process. Reported work records
are context, leaf-proof, branch, composition-pair and union-candidate
records in the new full certificate. Reuse means these records are
copied rather than searched or derived again; it does not mean they are
never rechecked.

Repair verifies the entire old and new proof, fingerprints interfaces,
and stores the complete reconstructed proof. This can take longer than
a cold solve on small instances or large edits. The delta can be larger
than the complete new proof. No constant-time checking, optimal
incremental ordering, unrestricted integer optimization or general
wall-clock speedup is claimed. The same bounded-domain, width and
frontier limits as 0.76 remain. A trusted model digest establishes
approved bytes, not the real-world appropriateness of its assumptions.

For a continuous family of jointly varying approved assumptions, see [certified sensitivity envelopes](CERTIFIED_SENSITIVITY.md).
