# Certified change intelligence (0.67)

An independently verifiable workflow explains *what a conclusion is*. A
certified revision explains exactly what changed between two approved
workflows, even if downstream computations were safely reused. This
works with both one-shot and incremental [certified workflows](WORKFLOWS.md).

The change certificate is derived exclusively from two separately
approved, independently reconstructed workflow packages. It does not
trust the cache, execution logs, an AI-generated explanation or a
difference supplied by the caller.

To isolate interactions between approved changes instead of only comparing endpoints, see [certified counterfactuals (0.68)](CERTIFIED_COUNTERFACTUALS.md).

## Worked example

    python revision_audit.py

The example compares the three-stage appointment workflow in two ways:

| Revision | Original comparison | Downstream group summaries |
| --- | --- | --- |
| 2025 values 18, 22 become 16, 24 | p90 changes; mean and median stay 20 | CSV bytes and claims stay identical; lineage changes |
| 2025 values 18, 22 become 20, 22 | Mean and median rise to 21 | Reconstructed CSVs change; final stage's 2025 sum increases from 40 to 42 |

The final stage is a comparison of **derived summaries**, not pooled
raw observations. Exact signed differences use rational strings (e.g.
`"1/3"`), not floating-point approximations. Insertion-trial minimum
differences are reported only if the trial settings match and both
minima exist; an unavailable breakpoint remains null.

The [recorded audit](revision_audit_results.json) includes exact package
and certificate fingerprints, lineage-only revisions, propagating
changes, a reversed comparison, independent verification in a fresh
process that never imports the interpreter, and rejection of a forged
certificate.

## Python API

```python
from kvz_revision import Revision, certify_revision, verify_revision

before = Revision(old_plan, old_assets, old_package, old_approved_sha256)
after = Revision(new_plan, new_assets, new_package, new_approved_sha256)
certificate = certify_revision(before, after)
check = verify_revision(certificate, before, after)
assert check["verified"]
```

Plan hashes must come from the trusted operator's independently
retained approvals: do not use a hash received from an untrusted
caller as authorisation. The audit uses local synthetic inputs and
therefore constructs its own known-fixture approvals.

## CLI

Use the installed `kivrenza-revision` command or
`python kvz_revision.py`. Seal and execute both workflow revisions as
described in [WORKFLOWS.md](WORKFLOWS.md). The following example
compares two separately approved plans/packages. Provide one repeated
binding per logical asset, pointing to the actual historical or revised
file. Here the same program files are used by both revisions.

    kivrenza-revision certify --before-plan old.plan.json --before-package old.package.json --before-trust-sha256 OLD_APPROVED_HASH --before-bind ask.kvz=ask.kvz --before-bind appointments.csv=old.csv --before-bind workflow_totals.kvz=workflow_totals.kvz --before-bind workflow_merge.kvz=workflow_merge.kvz --after-plan new.plan.json --after-package new.package.json --after-trust-sha256 NEW_APPROVED_HASH --after-bind ask.kvz=ask.kvz --after-bind appointments.csv=new.csv --after-bind workflow_totals.kvz=workflow_totals.kvz --after-bind workflow_merge.kvz=workflow_merge.kvz --out changes.json

Verify with the same before/after input and trust arguments, replacing
`certify` with `verify` and `--out changes.json` with `changes.json`.
If source changed, bind its exact historical and revised bytes separately.
Output uses exclusive creation; errors return no certificate.

## Certificate format and interpretation

Schema `kivrenza.certified-revision/1` binds both independently
checked workflow-plan and package SHA-256 hashes. It contains:

* Exact external asset and global workflow-limit differences.
* A lexically ordered union of stage IDs, classified as added, removed
  or retained. Each side has fingerprints for its independently
  reconstructed claim plus each comparison section.
* Section differences for program asset and source hash, input recipe,
  actual materialised input byte count/hash/alias, ordered parent
  lineage, full normalised stage contract, check results, comparison
  settings and independent result payload.
* Exact before/after parent claim hashes, including parents added or
  removed. The full ordered segment list is separately included in
  the lineage differences.
* Evaluation changes matching the 0.66 reuse criteria (source bytes,
  effective CSV bytes and full contract). Eligibility is determined for
  the same stage ID, not actual cache usage. A changed upstream claim
  may update lineage without invalidating the downstream evaluation
  if its materialised CSV is unchanged.

Section changes are deterministic JSON Pointer records with an
`added`, `removed` or `replaced` operation, and the exact applicable
`before`/`after` values. Missing values are distinguished from null.
Object keys are sorted and escaped according to JSON Pointer; arrays
are compared as ordered complete values rather than pretending to
infer element identity. The records are evidence differences, **not
commands** to apply to a live workflow.

For retained stages, group, field, target, reference and operator
must match before arithmetic comparison is permitted. Changed
identity is explicitly marked `comparable:false` with the changed
fields. Even matching syntactic identity does not prove equivalent
real-world data definitions: that remains the analyst's
responsibility. Shared measures report exact old/new group values,
after-minus-before differences, truth transitions and group count
changes; newly requested or removed measures are explicit. The
independent result section also includes any changed insertion-trial
details, disagreement and counts. Different trial assumptions disable
trial-minimum arithmetic. Missing or unachieved minima do not become
zero.

## Verification and bounds

Certification and verification independently reconstruct both
approved DAGs from the exact supplied assets using the existing
verifier, without invoking the Kivrenza interpreter. They derive the
complete certificate in deterministic order and compare exact
canonical bytes. A caller cannot establish a different result by
resealing its own hashes, omitting stages, altering numerical deltas,
reordering records, supplying duplicate keys or changing formatting.
Invalid input packages and stale approvals are refused before
difference calculation. Both workflow bounds remain active; a
cooperative overall revision timeout (default 600 seconds, maximum
600 seconds), cancellation, 8 MiB certificate size and 8,192 patch
records additionally bound revision construction. Output is
all-or-nothing. Python APIs raise a stable `RevisionDenied` on
failure; the CLI returns a nonzero exit status.

This does not prove causal attribution when multiple inputs,
programs or policies change simultaneously. It is a verified account
of observed differences between approved snapshots, not a
counterfactual analysis, signature, execution/resource attestation,
privacy mechanism or proof of actual cache reuse. It supports only
the certified comparison workflow subset, not arbitrary programs.
Exact result and policy changes may expose sensitive information;
share certificates only with authorised recipients.

## Reproduction

    python -m unittest test_revision -v
    python revision_audit.py --output results.json
