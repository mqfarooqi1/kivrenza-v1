# Portable evidence interface (0.60)

One interface now selects the existing independent evidence format for a
supported program. This is the v0.60 interoperability checkpoint, not a
new wrapper or an incompatible format change. Identical source and used
input bytes produce the same evidence document through the CLI, Python,
base R and local playground (subject to the playground's smaller limits).

## CLI

```sh
python kivrenza.py ask.kvz --portable-evidence answer.json
python kivrenza_audit.py answer.json --program ask.kvz --csv appointments.csv --json
```

For strict mean removal, person-level retention, retained records and
matched-pair removal, use the same export option. Verify these four
CSV-bound formats with only the original CSV:

```sh
python kivrenza.py reversal.kvz --portable-evidence reversal.review.json
python kivrenza_audit.py reversal.review.json --csv reversal.csv --json
```

For series provenance, supply the original program and its imports:

```sh
python kivrenza.py expression_history.kvz --portable-evidence series.review.json
python kivrenza_audit.py series.review.json --program expression_history.kvz --json
```

The older `--evidence`, `--comparison-evidence` and `--provenance`
options are unchanged. The auto-select mode always exports detached
evidence, refuses to overwrite, never embeds CSV or source files, and
does not silently fall back to a normal report.

## Python

```python
from pathlib import Path
from kivrenza_evidence import export, export_bytes, verify_bytes
from kivrenza_audit import audit

blob = export("ask.kvz")
with Path("answer.json").open("xb") as f:
    f.write(blob)

source = Path("ask.kvz").read_bytes()
data = {"appointments.csv": Path("appointments.csv").read_bytes()}
assert export_bytes(source, data) == blob
assert verify_bytes(blob, source, data) == audit(
    blob, program="ask.kvz", csv_path="appointments.csv")
```

The in-memory API accepts an exact program byte string and an explicit
mapping of safe local CSV/module basenames to bytes. It does not read
original files from disk; the file-based API resolves local basenames
beside the program. Input access is bounded and cached for the individual
export so engine execution and independent replay use identical bytes.
This is not a globally atomic filesystem snapshot across files.

## Base R

From the checkout, source the dependency-free R adapter:

```r
source("kivrenza.R")
kivrenza_evidence_export("ask.kvz", "answer.json")
report <- kivrenza_evidence_verify("answer.json",
                                  program = "ask.kvz",
                                  csv = "appointments.csv")
cat(report)
```

The R functions preserve original file bytes. They return the output path
and the versioned audit JSON text, respectively. They do not coerce exact
rational values through R doubles or require jsonlite. For an existing
data frame, write and retain the exact source CSV first. For collections
or disclosures provide a named character vector of logical input IDs
and file paths via `inputs`; disclosures also require `root`.

## Local playground

Start `python -m kivrenza_play` and choose a supported example, or load a
UTF-8 CSV and write the corresponding question.

- **Save evidence** independently checks the current program and inputs
  and downloads the original canonical evidence document.
- **Verify evidence** loads an individual detached evidence JSON and
  independently replays it against the current program and CSV/module
  bytes. It reports the number of verified claims and whether program
  source is attested.
- **Save report** is still ordinary interpreter output, not portable
  independent evidence.

The worker uses bundled modules and CSVs plus the one explicitly selected
UTF-8 CSV, with no general filesystem input route. Local export and
verification obey the existing 24,000-character program, 2 MB CSV,
4.5 MB request/response and 12-second worker limits. The browser rejects
evidence uploads over 3.5 MB. Use the CLI/Python/R audit path for
collections, disclosures, and larger individual evidence.

## Exact scope and compatibility

The default evidence families are the four CSV-only mean-removal
formats, exact grouped comparisons (including bounded insertion trials),
and traced linear series provenance. Unsupported questions, pipelines,
worlds and untraced models fail. Legacy removal evidence checks its
encoded comparison and exact CSV, not program source; it reports
`program_verified: false` even if the playground program locates the
correct CSV. Evidence is not a substitute for original inputs or data
quality checks.

Exact file bytes, including BOM and line endings, determine fingerprints.
When data comes from different writers or CRLF is converted to LF,
semantically identical values can still give different fingerprints.
No forced normalisation hides that fact. File-based export accepts
safe local basenames only; up to 128 used files, 32 MB aggregate used
input bytes and existing per-format replay bounds apply. A proof that
contains sensitive labels, statistics or selected formulas is still
sensitive; see [selective disclosure](DISCLOSURE.md) for member-level
disclosure, not field anonymisation.

## Reproducibility gates

```sh
python -m unittest test_portable_evidence test_playground
python check_portable_install.py
Rscript --vanilla test_evidence_bridge.R
```

The cross-interface suite tests all six evidence bytes and audit summaries,
stale inputs, tampered evidence, exact module bytes, an original input
changed after snapshot capture, local HTTP isolation and R export parity.
The R test runs automatically when Rscript is available, including standard
Windows installations; otherwise it is explicitly skipped. The offline
wheel gate requires local pip, setuptools and wheel, uses no index or
dependencies, installs to a temporary directory, and runs isolated Python
against all six original formats and the installed playground. It does not
modify the system environment. Public release and cross-platform validation
remain separate later gates.
