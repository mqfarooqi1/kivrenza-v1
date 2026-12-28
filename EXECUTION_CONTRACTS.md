# Machine-checkable execution contracts (0.64)

An execution contract makes an approved capability manifest more precise:
the trusted caller declares data preconditions, resource ceilings and
report release postconditions. The conditions are all mandatory. There is
no arbitrary code evaluation and no ability for a requesting program to
weaken the approved policy.

## Try the appointment comparison

First approve the exact program and data as a [capability manifest](CAPABILITIES.md):

    python kvz_capabilities.py grant ask.kvz --bind appointments.csv=appointments.csv --manifest approved.json

Then seal the supplied example [execution_contract.example.json](execution_contract.example.json):

    python kvz_execution_contract.py seal execution_contract.example.json --manifest approved.json --out contract.json

Review the canonical sealed contract and retain its printed SHA-256 in
trusted configuration. This hash now binds the exact capability manifest
hash, including the exact source, data and dependencies, as well as the
preconditions, postconditions and execution ceilings. Sealing and composition
are trusted operator actions; they must not be performed automatically on
untrusted policy requests.

    python kvz_execution_contract.py run ask.kvz --bind appointments.csv=appointments.csv --manifest approved.json --contract contract.json --trust-sha256 APPROVED_CONTRACT_SHA256

The installed command is `kivrenza-contract`. The CLI never infers
physical input paths from the program, and seal/compose create new files
exclusively. A run has no option to override the contract ceilings.

## Contract specification

A specification object has precisely three fields:
`limits`, `requires`, and `ensures`. Sealing adds the versioned schema
`kivrenza.execution-contract/1` and a manifest SHA-256. Rule IDs are
unique across both phases, 1–64 ASCII letters, digits, underscore or hyphen
(starting with a letter). At most 64 total rules and 128 KiB of sealed
policy are supported. JSON duplicate keys and noncanonical sealed forms
are rejected.

```json
{
  "limits": {"timeout_ms": 5000, "max_work": 1000, "max_report_bytes": 100000},
  "requires": [
    {
      "id": "appointment-schema",
      "kind": "csv",
      "alias": "appointments.csv",
      "columns": {"year": "integer", "days": "decimal"},
      "allow_extra": false,
      "min_rows": 6,
      "max_rows": 10000,
      "unique": []
    }
  ],
  "ensures": [
    {"id": "comparison-holds", "path": "/answers/mean/holds", "op": "eq", "value": true},
    {"id": "percentile-bound", "path": "/answers/p90/values/2026", "op": "le", "value": "12"}
  ]
}
```

### Input preconditions

A CSV rule checks one granted CSV asset: unique nonempty column names,
required columns (exact set unless `allow_extra`), inclusive row bounds,
rectangular records, and each declared column's scalar type:

| Type | Semantics |
| --- | --- |
| text | Any decoded cell, including an empty one |
| nonempty | A cell containing at least one non-whitespace character |
| integer | Plain signed or unsigned decimal integer, not exponent notation |
| decimal | Plain decimal with optional sign and fractional part |
| date | Strict calendar date in YYYY-MM-DD format |

Integer/decimal cells are limited to 256 characters. Composite keys
in `unique` must have no empty components and must not repeat. Key
equality is exact raw decoded text, not numeric, case-insensitive or
whitespace-normalised equality. For example, `001` and `1` differ.
Every key column must also be declared in the schema. Preconditions
scan at most 100,000 records and 128 columns per referenced CSV; the
capability input byte limits also apply.

Cross-file relationships are supported without requiring the engine's
join to run first. A foreign key rule is:

```json
{
  "id": "customer-reference",
  "kind": "foreign_key",
  "source": "orders.csv",
  "source_columns": ["customer_id"],
  "target": "customers.csv",
  "target_columns": ["customer_id"]
}
```

Each source tuple must be nonempty and present in the target; all target
tuples must have nonempty components. Target uniqueness is a separate
CSV rule. Composite key columns preserve the stated order. Only aliases
already granted in the bound manifest can be named in a rule. Contracts
do not silently validate columns or inputs for which no rule is declared.

### Output release conditions

Paths use JSON Pointer (the empty pointer selects the report itself;
~0 denotes a literal tilde and ~1 a slash). Array indexes must be
canonical nonnegative decimal indexes. A missing path fails closed,
including for comparisons and type checks. An explicit null is distinct
from a missing field.

| Operator | Meaning |
| --- | --- |
| exists | Path exists (including null); omit value |
| eq | Exact scalar JSON equality, including JSON type |
| ge, gt, le, lt | Exact rational ordering of integers or plain decimal/fraction strings |
| type | object, array, string, integer, boolean, null, or exact-number |
| size_le | Maximum number of array elements, object keys or string characters |

Numeric comparisons never approximate Python floats: those values are
rejected as nonexact numbers. Rational strings such as "57/5" compare
exactly; booleans are not integers. Use strict scalar equality to compare
a string as a string. Conditional/wildcard paths, custom expressions,
arbitrary scripts, and arbitrary floating-point tolerances are not
supported.

## Composition without authority expansion

    python kvz_execution_contract.py compose first.json second.json --manifest approved.json --out combined.json

All components must bind the same exact canonical capability manifest.
Composition is conjunction: union rules by ID and use the tightest
(non-null minimum) timeout, report-byte and logical-work ceilings.
Null work means unlimited logical work, not zero. Identical repeated
rules deduplicate; conflicting definitions for one ID reject rather than
choosing the last rule. The resulting canonical composition is associative,
commutative and idempotent for compatible policies. The combined
contract has a new hash which must be reviewed and separately trusted.
No underlying input permission is added.

## Runtime and receipts

The parent validates the approved contract hash and manifest binding,
checks source/asset hashes, and evaluates data preconditions before
launching the worker. The worker independently revalidates the approved
bundle, exact limits and preconditions, then executes the unchanged
interpreter. Postconditions are evaluated before committing the report.
The parent checks the capability receipt and reevaluates report
postconditions, comparing the resulting contract receipt to the worker's.
This yields the unchanged ordinary report only when all checks succeed.

The successful outcome contains a `contract_receipt` with the exact
contract, manifest and canonical report hashes plus the passed rule IDs.
In Python:

```python
from kvz_execution_contract import seal_contract, run_contract, verify_contract_receipt
from kvz_capabilities import sha256

contract = seal_contract(approved_manifest, trusted_spec)
approval = sha256(contract)  # retain in trusted configuration
out = run_contract(source_bytes, approved_files, approved_manifest, contract,
                   trusted_sha256=approval)
if out["status"] == "completed":
    verify_contract_receipt(out["contract_receipt"], contract,
        approved_manifest, source_bytes, approved_files, out["report"],
        out["capability_receipt"], approval)
```

`verify_contract_receipt` rechecks the exact binding, input and output
conditions and capability receipt consistency; it does not independently
rerun the interpreter, prove actual resource usage or attest a remote
machine. The existing independently replayed evidence formats remain
separate. An approved contract is not a digital signature.

A preflight or postcondition failure returns `status: "rejected"`,
`reason: "contract_denied"`, a stable denial code, rule ID and
`contract_stage`. No report, capability receipt or contract receipt is
returned. Invalid approval hashes or malformed contract artifacts raise
an approval error before execution (CLI exit 2). Interrupted runs (CLI
exit 3) and runtime failures also contain no result or receipts. The
first failure in sorted rule-ID order is reported; no raw cell or partial
report is returned as part of the contract-denial diagnostic.

The timeout includes byte-API preflight and supervised execution.
Parent validation is cooperative and the worker can be killed, not a
hard real-time deadline. The work ledger covers the existing metered
comparison interpreter only, not CSV preflight or output validation.
Contracts with a finite work cap reject unsupported metering modes.
Temporary storage uses the interpreter default index threshold of 16 MiB.
The output byte cap covers the ordinary compact report, excluding receipts.
This is not an OS security sandbox, privacy guarantee, RAM quota, or
tenant isolation. Authorised data can still produce sensitive output,
and a contract does not automatically redact or infer confidentiality.

## Validation

    python contract_audit.py --output results.json
    python -m unittest test_execution_contract test_capabilities test_guard -v

The [recorded audit](contract_audit_results.json) completed a composed
schema and result contract at 65 logical work units under the strict
100-unit ceiling, matching the full ordinary report. A higher row floor,
duplicate key, false release condition and zero work budget each stopped
without a report. The tests exercise composite foreign keys, typed rows,
exact rational predicates, strict paths, composition properties,
authority and receipt tampering, and CLI execution. These are synthetic
fixtures, not external validation.
