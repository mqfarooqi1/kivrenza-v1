# Capability-scoped execution (0.63)

Kivrenza now separates a program's input requests from the trusted
operator's authority to provide those inputs. A canonical capability
manifest binds the exact program bytes, exact input bytes and static
dependency graph to an independently trusted SHA-256 fingerprint. A
guarded worker executes through a read-only byte namespace with no
ambient directory fallback.

This mode is intended for host applications orchestrating user- or
AI-generated Kivrenza programs. It is **language-level input mediation,
not an operating-system sandbox**.

## Two distinct operations: grant and run

The trusted operator creates the grant using explicit bindings. A binding
maps a logical name in a program to a file chosen by the operator; it
need not share the physical filename or directory.

    python kvz_capabilities.py grant ask.kvz --bind appointments.csv=appointments.csv --manifest approved.json

Review the printed manifest: it lists the source SHA-256, each supplied
asset's byte count, SHA-256 and permission, and every static dependency.
Keep its printed manifest SHA-256 in trusted configuration, separate
from any program or agent that requests execution. Grant creation never
automatically opens a referenced filename or follows a program-provided
path. An existing manifest cannot be overwritten by this command.

Then supply the approved manifest and **the previously trusted hash**.

    python kvz_capabilities.py run ask.kvz --bind appointments.csv=appointments.csv --manifest approved.json --trust-sha256 APPROVED_HASH --timeout-ms 5000 --max-work 1000

With an installed package, use `kivrenza-capabilities grant` and
`kivrenza-capabilities run` instead. A hash supplied by the requesting
program itself is not authority. There is no signature service or
identity provider in this milestone: the trusted host is responsible for
approving grants and retaining the hash out of band.

## Python API (no ambient input file access)

```python
from kvz_capabilities import grant, sha256, run_capability, verify_receipt

# approved_source and approved_csv are bytes selected by the trusted host.
files = {"appointments.csv": approved_csv}
manifest = grant(approved_source, files)
approval_hash = sha256(manifest)  # store in trusted application configuration

# During a later request, use the stored approval hash, not a new one
# generated from untrusted manifest bytes.
outcome = run_capability(approved_source, files, manifest,
                         trusted_sha256=approval_hash,
                         timeout_ms=5000, max_work=1000)
if outcome["status"] == "completed":
    verify_receipt(outcome["capability_receipt"], manifest,
                   outcome["report"], approval_hash)
else:
    print(outcome["status"], outcome["reason"], outcome.get("denial"))
```

The byte-only API does not read the original host files. The caller
selects and reads approved data. The parent checks authority, exact
program hash, exact grant set, byte counts and asset hashes **before**
constructing the worker snapshot; the worker independently repeats
these checks and recomputes the dependency graph from exact bytes.
The worker receives no data directory, resolves only the logical names
in the approved snapshot, and never receives the original physical input
paths. JSON input and manifest decoding reject duplicate keys.

The current permissions are `read_csv` and `import_module`. Static
dependencies cover comparison and removal questions, paired comparisons,
effects, pipeline `take` and `connect`, model `each` and pure module
imports, including transitive imports. Pure models and worlds need no
asset grants. Unknown versions, other file types, extra grants, missing
grants, aliases with path components, Windows device names, and
case-colliding aliases are rejected. Module cycles and impure modules
are rejected. The graph records static dependency edges, not a
per-statement dynamic caller-identity trace; the namespace enforces the
exact global grant set. All declared assets must actually have been read
for a successful receipt.

CSV assets can be at most 8 MiB each; modules and the root source at
most 1 MiB each, with at most 64 assets and 16 MiB combined input bytes.
The canonical manifest is capped at 128 KiB. These intentionally
conservative prototype limits keep approval and snapshot transport
bounded. They are not limits on total process memory. Aliases are
case-sensitive portable ASCII basenames with CSV or KVZ extensions.
CSV input and pure modules are the only supported asset types; external
database connections, Parquet and arbitrary file paths are not granted.

## Execution receipt and failure semantics

Completed outcomes augment the unchanged guarded-run envelope with
`capability_receipt` (schema `kivrenza.capability-receipt/1`), containing:

- SHA-256 of the trusted canonical manifest and the exact program.
- SHA-256 of the exact report serialised as sorted, compact ASCII JSON.
- One read entry per granted asset with its permission, bytes, SHA-256
  and actual number of successful snapshot reads.

For example, streaming validation can read the same authorised CSV
twice; both passes receive identical snapshot bytes. Shared module
imports can have multiple graph edges but only one actual load.

The parent verifies the receipt against the exact manifest and returned
report before committing success. `verify_receipt` verifies these
consistency relationships, not the truth of a claimed read count or
actual execution on an untrusted remote machine. The receipt is not
independently replayed statistical evidence, a signature, remote
attestation or privacy guarantee. The ordinary interpreter report and
its evidence fingerprints remain unchanged. Portable evidence export
and independent replay are separate operations.

Denials use `status: "rejected"`, `reason: "capability_denied"` and a
stable `denial` code, such as `approval_hash_mismatch`, `missing_grant`,
`unused_grant`, `manifest_input_mismatch` or `runtime_denied`.
Malformed manifests and invalid approval hashes are rejected. CLI
malformed arguments or unreadable explicitly selected files can fail
before execution and use argument-error output. No rejected, failed
or interrupted execution contains a report or capability receipt.
Logical-work limits, cancellation and deadline supervision carry over
from [guarded execution](GUARDED_EXECUTION.md); deterministic work
metering remains limited to supported CSV comparisons. The deadline
includes the byte API's preflight and snapshot transport, with checks
before launching the worker. Host file selection, file reading and
grant creation occur before that call. Parent-side hashing, encoding,
decoding, scheduling and cleanup are bounded or cooperative operations,
not hard real-time preemption.

## Security boundary

The snapshot is passed to the supervised worker in its private temporary
directory, including unencrypted input bytes encoded as base64. It is
removed during normal supervisor cleanup; this is not secure deletion.
The program can derive sensitive values from authorised data, so the
manifest does not restrict disclosure or redact the report. Kivrenza's
interpreter, permitted native dependencies and Python runtime are
trusted. The process can still use ambient OS facilities (for example,
Python imports and temporary SQLite storage). A compromised interpreter
or native library is outside this boundary. This does not enforce
filesystem/network permissions, credential isolation, CPU or memory
quotas, cryptographic signatures, or tenant isolation. A deployment
for untrusted tenants needs additional OS-level containment.

## Reproducible validation

    python capability_audit.py --output results.json
    python -m unittest test_capabilities test_guard -v

The release audit uses an explicit trusted allowlist of repository
fixtures. It compares completed reports with ordinary execution and
validates receipts. The adversarial checks reject missing or extra
grants, changed program/data bytes and an untrusted approval hash.
The test suite also attempts traversal, reserved aliases, transitive
module cycles, impure modules, fabricated graphs, malformed canonical
manifests, receipt tampering, cancellation and size limits. Neither
the audit nor the tests establish OS sandbox security.
The recorded audit completed all 21 report/receipt checks and five attack denials.
Hashes bind exact bytes (including line endings), so a checkout using
different line-ending conversion may produce different hashes while
still passing report parity.
See [recorded fixture audit](capability_audit_results.json).
