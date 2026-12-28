# Migrate to Kivrenza 1.0

Install the authorised 1.0 wheel in a fresh Python environment alongside
your existing installation. Keep the original `.kvz`, data and any imported
`.kvz` modules together, along with saved reports and evidence. The 1.0
release keeps the [0.90 syntax](SYNTAX_CANDIDATE.md), Python distribution
name `kivrenza-lang-prototype`, and existing command names. See the
[private install instructions](SUPPORT.md#installation).

Use `--inspect` to identify the form and `--check` to run it against the
supplied files. Save the new report to a different path while comparing it.

```sh
python -m kivrenza sales.kvz --inspect
python -m kivrenza sales.kvz --check
python -m kivrenza sales.kvz --json > sales-1.0.json
python -m kivrenza sales.kvz --verify sales-1.0.json
```

| Tested release | Programs replayed |
| --- | --- |
| 0.40 | `demo`, `reversal`, `uncertainty`, `worlds`, `sales`, `ask` |
| 0.53 | `history`, `short`, `later` |
| 0.70 | `expression_history`, `retain`, `paired`, `history_window` |
| 0.90 | All 45 bundled playground programs |

Reports were captured by running the interpreters at those commits on the
same input bytes. The installed gate replays the 13 legacy cases and 45
v0.90 gallery cases against their baselines. It compares
exact values and fingerprints directly and normalises floating-point values
to nine significant digits to accommodate platform math libraries. The
[candidate manifest](release_candidate.json) records the commit, input
digests and expected report digest for each case.

## Optional source conversions

`python -m kivrenza short.kvz --expand` prints the explicit `use` and
`challenge` form. The tests cover both `short.kvz` and the minimum-retention
variant `retain.kvz`. They compare results after expansion, formatting and
conversion to CRLF with a UTF-8 BOM.

Formatting or editing changes the source fingerprint. Preserve the old files
to replay an existing report. Generate a fresh report for the revised source
and verify it against that source with `--verify`. The release gate checks
both rejection of the stale report and verification after regeneration.

## Existing portable evidence

Replay archived evidence using its original input bytes. The migration gate
verifies and reproduces the four archived removal packages for `reversal`,
`retain`, `people` and `paired`. The `people` package replays directly from
its embedded CSV; the others use their detached inputs. Their audit summaries cover their declared
claims and report `program_verified: false`. For source-bound comparison and
provenance formats, keep the exact program and required input bytes. See the
[portable evidence guide](PORTABLE_EVIDENCE.md).

For approved workflow and strategy certificates, preserve the exact approved
plans, asset bytes, option values and independently recorded digests. The
v0.65 sample workflow used a final CRLF in `workflow_totals.kvz` and
`workflow_merge.kvz`. The archived audit reconstructs those bytes with
`python -B workflow_audit.py --archived-inputs`. To adopt LF copies, re-seal
and review the new plan and replay its package against the new trusted hash.

If you need to roll back, run the earlier authorised version with the saved
original input and evidence files. Outputs generated after migration have
their own source bindings.

```sh
python -B check_portable_install.py --references
```
