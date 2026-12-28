# Reproduce the Kivrenza 1.0 reference results

From the authorised 1.0 checkout, install `setuptools>=77.0.3` and `wheel`
into a Python environment for building. Node.js runs the packaged editor
checks.

```sh
python -m pip install 'setuptools>=77.0.3' wheel
python -u -B check_portable_install.py --references
```

The gate builds the release wheel, creates a disposable virtual environment,
and installs the exact wheel without dependencies. It runs outside the source
directory with the user Python environment excluded. The fixture staging step
copies test code and inputs into the fresh installation without replacing any
installed module. The gate also invokes the installed console script and
checks that the wheel and VSIX carry the repository licence.
The bundled `.kvz` and CSV fixtures are checked out as LF on every platform
so their recorded byte fingerprints agree. Git preserves the original licence
bytes on checkout for the wheel and editor comparison.

| Reference set | What the gate reproduces |
| --- | --- |
| 45 gallery programs | Full installed file and playground reports against the v0.90 baseline. Floating-point values use nine significant digits for cross-platform comparisons. Exact strings, counts and fingerprints are checked directly. |
| 25 computational audits | The checked-in numerical results, reported decisions, proof bindings, independent replay and rejection outcomes. Runtime version, operating system and recorded clock measurements are informational. |
| Historical benchmark files | Three quantile report fingerprints, rank-index counters and the guarded work-budget boundaries. Historical wall time, memory and speedup measurements stay in their original snapshots. |
| Migration and package regressions | The frozen 51-source corpus, 13 earlier program reports, four archived evidence packages and the full installed Python regression suite. Node checks run against files extracted from the versioned VSIX. |
| R and data adapters | Base-R tables and byte-identical portable evidence, Arrow and Parquet, DuckDB and PostgreSQL using dedicated test data. |

The [reference manifest](reference_results.json) lists the gallery and audit
inventory. The [migration manifest](release_candidate.json) keeps the
original commit and input bindings for earlier cases. The branding inventories
describe repository history and remain archival records.

The capability audit still verifies the exact receipt against the local
report. If a platform's floating-point representation changes a report hash,
the full report must also match its portable gallery fingerprint. Other
input and proof fingerprints remain exact.

To require the live interop set, provide `Rscript` and a disposable PostgreSQL
test database through `KIVRENZA_TEST_DSN`. The command installs the optional
data dependencies into the disposable environment. The private Linux release
job supplies a runner-local database and R.

```sh
python -u -B check_portable_install.py --references --with-interop
```

The offline profile prints skipped optional checks. The interop profile fails
if a required adapter or R replay is skipped. A green release matrix includes
both profiles. The gate records what a reviewer can reproduce from the
authorised package with these fixtures.
