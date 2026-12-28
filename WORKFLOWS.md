# Certified multi-stage workflows (0.65)

Previous evidence collections could declare dependencies, but did not
establish that a later computation actually consumed data derived from
an earlier claim. A certified workflow now binds static programs and
external inputs to an exact approved DAG, materialises deterministic
CSV handoffs from independently reconstructed claim payloads, and
replays the entire graph without invoking the interpreter.

The first certified subset is a simple two-group CSV `ask` comparison
with an optional bounded insertion trial: the same independently
verified fragment as [comparison evidence](AUDIT.md). No other program
family is silently accepted as independently verified.

For repeated revisions, see [incremental certified workflows (0.66)](INCREMENTAL_WORKFLOWS.md). The independent package format and verifier are unchanged.

For independently verifiable before/after differences, see [certified change intelligence (0.67)](CERTIFIED_REVISIONS.md).

## Try the three-stage workflow

The supplied [workflow.example.json](workflow.example.json) defines
three comparisons. The first calculates appointment statistics.
The second consumes exact group means from that claim; the third
concatenates the original group medians and the second stage's means.
This is an intentional comparison of **derived summaries**, not a
pooled raw-observation estimate. Handoffs preserve this distinction.

Approve the exact root assets using explicit host-selected paths:

    python kvz_workflow.py seal workflow.example.json --bind ask.kvz=ask.kvz --bind appointments.csv=appointments.csv --bind workflow_totals.kvz=workflow_totals.kvz --bind workflow_merge.kvz=workflow_merge.kvz --out approved-workflow.json

Review the printed workflow plan and retain its SHA-256 in trusted
configuration. It binds the exact bytes of the programs and original
data; every handoff recipe, stage contract and limit is also bound.
The CLI does not infer physical paths from the source or grant extra
assets.

    python kvz_workflow.py run approved-workflow.json --bind ask.kvz=ask.kvz --bind appointments.csv=appointments.csv --bind workflow_totals.kvz=workflow_totals.kvz --bind workflow_merge.kvz=workflow_merge.kvz --trust-sha256 APPROVED_HASH --out certified.json

Then independently reconstruct and verify the package:

    python kvz_workflow.py verify approved-workflow.json certified.json --bind ask.kvz=ask.kvz --bind appointments.csv=appointments.csv --bind workflow_totals.kvz=workflow_totals.kvz --bind workflow_merge.kvz=workflow_merge.kvz --trust-sha256 APPROVED_HASH

Use `kivrenza-workflow` in an installed environment. Seal and run
outputs are exclusively created, not overwritten. The package does not
include original raw CSV bytes, and does not require materialising
intermediate CSV files on disk.

## Plan and handoff semantics

The input specification has `limits` and `stages`. The canonical
approved plan has schema `kivrenza.workflow-plan/1` plus exact asset
names, byte counts and SHA-256 hashes. At most 16 stages are supported.
Every stage has an ASCII ID, an exact bound program asset, one CSV
input specification and a stage contract. The program must parse in
the independent comparison verifier, and the input alias must be the
same safe CSV basename named in that program.

An external input has the form
`{"alias":"appointments.csv","asset":"appointments.csv"}`.
The host may bind a logical asset to another physical filename. All
external assets must be used by the plan.

A dependent input has a list of column names and one or more ordered
segments:

```json
{
  "alias": "stage_values.csv",
  "columns": ["year", "total"],
  "segments": [
    {
      "stage": "original",
      "path": "/result/answers/median/values",
      "fields": [{"key": true}, {"path": ""}]
    },
    {
      "stage": "group-totals",
      "path": "/result/answers/mean/values",
      "fields": [{"key": true}, {"path": ""}]
    }
  ]
}
```

Edges come only from actual segments and determine the topological
execution order (lexical stage ID among ready stages). Self-edges,
missing dependencies and cycles are rejected. Stage declaration order
does not change the canonical plan. The segment order, however, is
significant and explicitly approved. Each segment selects an object or
array in a previously independently reconstructed comparison payload
using a JSON Pointer. Object entries are sorted by their exact string
keys, and arrays retain index order. The `fields` list maps each row
to the declared columns: `{"key":true}` uses the object key or array
index, `{"path":"..."}` selects a value within that row (empty path
selects the row itself), and `{"literal":"..."}` supplies trusted
constant text.

Exact strings and bounded integers are allowed. Null, boolean,
floating-point and non-scalar cells are rejected, and rational strings
are not silently converted to rounded decimals. A rational such as
"57/5" remains exact text: if the downstream column requires a plain
decimal, it rejects the handoff. CSV uses UTF-8, CRLF record endings
and standard CSV escaping. Concatenation never infers a relational
join or statistical weighting. Columns, segments, cell lengths, rows
and byte sizes are explicitly bounded.

### Stage contracts

A stage uses the [execution contract](EXECUTION_CONTRACTS.md) spec:
typed CSV preconditions, exact output conditions and resource ceilings.
Unlike ordinary execution contracts, workflow `ensures` apply to
**the independent comparison payload**:

```json
{"id":"claim-holds","path":"/result/answers/mean/holds","op":"eq","value":true}
```

The payload contains `comparison` metadata, exact `result` counts,
answers, disagreement and original source/input hashes. There are
no engine-specific status strings, timings, mutable report metadata
or unverified output fields available for handoff.

The coordinator checks input conditions, independently recomputes the
claim and checks its output conditions. It then runs the actual
interpreter through capability-scoped, guarded contract execution.
The per-stage manifest is created from only the bytes authorised by
the exact plan (external binding or reconstructed CSV); the engine
contract enforces the stage preconditions and limits. Its claim
projection must agree byte-for-byte with the independent recomputation.
No package is published on an engine discrepancy or failed condition.

## Independent verification

The completed package schema is `kivrenza.certified-workflow/1`.
It holds the trusted workflow-plan hash, ordered stage records,
input alias and byte fingerprint, source stage IDs and independently
certified claim hashes for each handoff, the exact comparison payload,
and passed precondition and postcondition rule IDs.

A verifier does not trust the supplied stage results: it reconstructs
the entire DAG from the separately approved plan and exact original
assets. It evaluates preconditions, independently recomputes each
comparison, checks postconditions, reconstructs each generated CSV
from the newly computed claims and compares the **entire canonical
package** to the provided bytes. Modified claims, omitted stages,
resealed handoff hashes, altered rule IDs, and noncanonical package
bytes are rejected. Verification invokes neither the Kivrenza
interpreter nor a contract worker. This is statistical claim and
dataflow verification, not proof that someone actually ran a worker
or complied with runtime resource usage. The verifier independently
establishes the supported claims even if no original execution took
place.

The workflow is all-or-nothing: a failed stage or interruption returns
a status and reason without the package. Previous stages may have
computed internally; their claim records are not emitted on failure.
Only a completed workflow produces a package (CLI exit 0).
Rejections/approval errors exit 2, interruption exits 3.

## Resource scope and limitations

The trusted plan imposes a global cooperative deadline and compact
package size ceiling (at most 8 MiB) and the stage contracts impose
existing guarded engine limits. Deadlines are checked during input
scans, handoff generation and independent breakpoint recomputation.
Parent scheduling, parsing, hashing, sorting and cleanup can exceed a
requested deadline; this is not hard real-time preemption. The stage
logical-work meter covers only the interpreter, not independent
verification or workflow orchestration. The independent verifier
retains its own bounds: at most 32 measures, 100,000 rows and 5,000
hypothetical insertions per comparison. Workflow assets retain the
capability size and safe-name limits; generated CSV is at most 8 MiB,
100,000 rows, 32 columns and 4,096 characters per cell (the comparison
checker can apply a stricter numeric-token limit).
All stages execute sequentially; no parallel worker scheduling is
claimed.

This is not a privacy or OS sandbox, nor a digital signature or remote
attestation. Exact claim payloads can disclose sensitive derived
values. Use the existing selective-disclosure and containment
mechanisms where appropriate. Arbitrary pipelines, complex models,
or generic Python code are not certified by this milestone. The
independently verified payload is deliberately narrower than the
ordinary full Kivrenza report.

## Reproduction

    python workflow_audit.py --output results.json
    python -m unittest test_workflow -v

The [recorded audit](workflow_audit_results.json) ran the three-stage
workflow twice, obtained identical canonical packages, verified three
handoff segments in a fresh process without importing the interpreter,
and rejected forged results and a failed final-stage condition.
Fingerprints bind exact bytes including line endings, so a checkout
with line-ending conversion may produce different hashes but must
still pass exact parity and independent reconstruction.
