# Incremental certified workflows (0.66)

Repeated analytical revisions should not require running the full approved
workflow again. Kivrenza now has a transactional, content-sensitive
engine for the certified comparison subset introduced in
[0.65](WORKFLOWS.md). A refresh still produces an ordinary
`kivrenza.certified-workflow/1` package with all current claim and lineage
fingerprints. The independent checker and existing one-shot CLI do not
change.

To independently distinguish claim changes, dataflow changes and policy changes between two completed revisions, see [certified change intelligence (0.67)](CERTIFIED_REVISIONS.md).

## Run the working example

    python incremental_workflow_audit.py

The audit constructs four separately sealed synthetic revisions of the
three-stage appointment workflow and compares every successful refreshed
package with a full recomputation, including independent replay.

| Revision | Computed | Reused | Explanation |
| --- | ---: | ---: | --- |
| First approved plan | 3 | 0 | No prior evaluations |
| Identical revision | 0 | 3 | All computation inputs match |
| Change 2025 values 18, 22 to 16, 24 | 1 | 2 | Mean and median stay 20, so both downstream CSVs stay identical despite changed source claim and lineage |
| Change 2025 values 18, 22 to 20, 22 | 3 | 0 | Mean and median change to 21, so the resulting handoffs change |

The final stage compares derived summaries, not the pooled raw observations.
The audit additionally rejects a deliberately under-budget revision; the
last successful generation remains available.

## Python API

Keep a session in a trusted application or a notebook. It has no ambient
filesystem access or automatic plan approval. Each call requires the
current separately approved plan, explicit asset bytes and trusted hash.

```python
from kvz_workflow import IncrementalWorkflow, verify_workflow

session = IncrementalWorkflow()
result = session.run(approved_plan, approved_assets,
                     trusted_sha256=operator_approved_hash)
if result["status"] == "completed":
    print(result["computed"], result["reused"], result["decisions"])
    verify_workflow(result["package"], approved_plan, approved_assets,
                    trusted_sha256=operator_approved_hash)
# Apply a new separately reviewed plan and exact asset snapshot:
updated = session.run(next_plan, next_assets,
                      trusted_sha256=next_operator_approved_hash)
```

Use `seal_workflow` or `kivrenza-workflow seal` to construct plans for
operator review. The synthetic audit calculates approval hashes locally
only because its inputs are known test fixtures. Do not accept the hash
from an untrusted request as authorization. The ordinary workflow CLI
continues to seal, run and independently verify packages one at a time.

## Exact invalidation

Evaluation proceeds in the current graph's deterministic topological
order. Every stage re-materialises its authorised input, including
current parent claim hashes, even on a cache hit. Eligibility is
scoped to a matching stage ID in the immediately preceding successful
generation and requires equality of:

* SHA-256 of the exact source-program bytes;
* CSV alias, byte count and SHA-256 of the exact materialised CSV bytes;
* SHA-256 of the full canonical stage contract (including limits).

A changed source, effective input, or contract causes a guarded engine
run and independent claim recomputation. A new stage computes. A
deleted stage is evicted at the next successful commit. A changed
parent ID, recipe, or claim that produces identical CSV content need
not trigger further evaluation. This is an early cutoff based on
*actual content*, not a stale dependency graph nor statistical
approximation. Fresh lineage records and the new approved workflow
hash are always assembled into the package. Stage decisions
(`computed` or `reused`, with `new_stage`, `program`, `input`,
`contract` change reasons) are diagnostic, not certified runtime
attestations. The generation counter advances only on success.

## Transaction and trust boundaries

Only the last successful generation is retained, with at most 16
stage records bounded by the previous approved package limit (at most
8 MiB of package content), plus a small index. Cached payloads are
private immutable canonical bytes; no external package can seed the
cache. The implementation does not persist results across processes,
share caches between sessions, or attest to tamper-proof memory.
Use distinct sessions for distinct users/trust domains, and call
`session.clear()` to discard reusable evaluations. Concurrent/reentrant
runs and clear attempts on a busy session are refused. The normal
approval, package limit, cancellation and workflow deadline apply on
every run, including all-cache-hit revisions. On cache hits no new
stage worker runs and no new stage resource usage is asserted: the
full exact contract was successfully evaluated in the cached
generation. On any failure or interruption, no partial package or
revision diagnostics are returned and the committed generation remains
unchanged.

The cache is a performance optimization, not the basis of third-party
trust; independent verification still reconstructs all comparisons
and handoffs from scratch without the interpreter. This is not a
distributed cache, proof of runtime resource compliance, digital
signature, privacy protection, or general-purpose incremental
compiler. SHA-256 collision resistance and a trusted process/runtime
are assumed; hashing, input snapshotting and independent verification
still cost work. No cross-machine speed claim is implied.

## Reproduction

    python -m unittest test_incremental_workflow test_workflow -v
    python incremental_workflow_audit.py --output results.json

The [recorded run](incremental_workflow_audit_results.json) reports actual
engine and independent recomputation calls during refresh, exact
package parity, independently verified results and local elapsed
times. Independent validation and reference recomputation are not
included in the refresh elapsed time.
