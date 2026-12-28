# Independent statistical evidence and unified audit (0.57)

For the common auto-select exporter and cross-interface reproducibility gate see [Portable evidence](PORTABLE_EVIDENCE.md).

## Verify a multi-measure question

A source-bound evidence format checks both the question and the original CSV,
without requiring the Kivrenza interpreter at verification time.

```sh
python kivrenza.py ask.kvz --comparison-evidence answer.json
python kivrenza_audit.py answer.json --program ask.kvz --csv appointments.csv --json
```

Or use the independently runnable checker directly:

```sh
python kivrenza_comparison_verify.py answer.json --program ask.kvz --csv appointments.csv
```

Installed commands: `kivrenza-audit`, `kivrenza-comparison-verify`.

The supported example is:

```kvz
from "appointments.csv"
ask mean, median, p90 of days by year
is 2026 below 2025?
try up to 10 more at 40
```

The exact mean first fails by tying after 2 added records; the median
first reverses after 4, and p90 after 1. These are synthetic sensitivity
calculations under a specified hypothetical insertion, not instructions
to change observations.

The versioned `kivrenza.group-comparison/1` format includes program and CSV
SHA-256 fingerprints, comparison specification, counts, exact rational
statistics, strict verdicts, disagreement and optional insertion trial
results. The independent parser reads the original question, sorts exact
observations and uses linearly interpolated rank q*(n-1)/100. It scans
every trial candidate in increasing order, independently of the engine's
binary-search/analytical approach. A minimum of 0 means initially false,
null means no failure within budget, and a positive minimum includes the
previous and current exact values and whether failure is a tie or reversal.
Engine-specific status text and internal fingerprints are not attested.

## One verification command, explicit coverage

The audit router recognises six individual formats, [detached evidence collections](COLLECTIONS.md) and [selective disclosures](DISCLOSURE.md):

| Format | Required original inputs | Attested scope |
| --- | --- | --- |
| strict-mean-removal/1 | CSV | Strict mean minimum removal witness |
| strict-mean-removal/2 | CSV | Mean reversal with retention floor |
| strict-mean-removal/3 | CSV | Person-level mean reversal with retention floor |
| paired-mean-removal/1 | CSV | Matched-pair mean removal witness |
| series-provenance/1 | Program and referenced modules | Selected expression closure and exact linear results |
| group-comparison/1 | Program and CSV | Exact grouped statistics, strict verdicts and optional bounded insertion trial |
| evidence-collection/1 | Explicit logical input bindings | Independent replay of every member, shared input anchors and declared dependency graph |
| evidence-disclosure/1 | Independently trusted root and only disclosed logical input bindings | Merkle membership and independent replay of disclosed members, not hidden evidence |

Legacy evidence with embedded CSV can be checked without `--csv`. These
legacy removal formats do not attest the original program, only their
embedded comparison specification and input data. The audit command
reports `program_verified: false` in those cases.

```sh
python kivrenza_audit.py reversal.evidence.json --csv reversal.csv
python kivrenza.py expression_history.kvz --provenance series.json
python kivrenza_audit.py series.json --program expression_history.kvz
```

The machine-readable result `kivrenza.audit-result/1` includes
`verified`, `evidence_format`, `claim_count`, `program_verified`,
input fingerprints and explicit coverage. Unsupported formats, wrong input
types, malformed JSON and inconsistent evidence fail with a nonzero exit;
no silent fallback occurs. Add `--sha256 HEX` to require an independently
trusted fingerprint of the evidence file. Evidence files do not choose
paths to read: the user explicitly supplies the program and/or CSV.
For series provenance, its existing verifier loads local function modules
from the supplied program's source directory.

To verify without the package, copy the trusted files
`kivrenza_audit.py`, `kivrenza_verify.py`,
`kivrenza_provenance_verify.py` and `kivrenza_comparison_verify.py`
into one directory and run the audit command with Python 3.10+.
The comparison checker alone works independently as well. For collections, also copy `kivrenza_collection.py` and use explicit `--input ID=PATH` bindings instead of `--program` and `--csv`. For disclosures also copy `kivrenza_disclosure.py` and require `--root HEX`.

## Limits and trust boundary

The new comparison format is restricted to simple, two-group CSV questions,
optionally followed by one bounded insertion trial. It accepts mean, sum,
min, max, median and p0 through p100 (up to 32 distinct measures).
It limits source to 64 KB, CSV to 16 MB / 100,000 records,
numeric tokens to 128 characters, trial budget to 5,000 records and
comparison evidence to 1 MB. The audit router limits total evidence to
24 MB. Larger jobs, subgroup decomposition, Parquet, pipelines and
other trial types are rejected or require a different evidence format.

Export does not overwrite an existing file and excludes raw CSV and program
text, but exact statistics, sample sizes and group labels may still disclose
sensitive information. Checksums do not authenticate authors, prove data
quality or prevent coordinated replacement of source, data and evidence.
Compare independently trusted fingerprints; treat the audit summary as a
report of verification performed, not a cryptographic signature or a privacy
guarantee.
