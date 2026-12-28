# Verify a reversal without installing Kivrenza

For automatic format routing and exact multi-measure comparisons, see [unified audit](AUDIT.md).

For matched cohorts see [standalone paired verification](PAIRED.md#standalone-verification).

[Optional retention rule and version 2 evidence](RETENTION.md).

The standalone checker needs Python 3.10 or later. Use a trusted copy
of [kivrenza_verify.py](kivrenza_verify.py). It uses the standard library,
reads data only and does not execute an Kivrenza program from the package.

## Try the synthetic example

```sh
python -I -S kivrenza_verify.py reversal.evidence.json --csv reversal.csv
```

The checker independently finds that removing record 3 moves the target
mean from 9 to 21/2 (10.5) against a reference of 10. A tie does not
count. This checks sensitivity under the stated assumptions. It provides
no justification for deleting a real observation.

## Create a package

```sh
python kivrenza.py reversal.kvz --evidence review.json
python kivrenza_verify.py review.json --csv reversal.csv
```

The export command creates a new file and refuses to overwrite an existing
one. Keep the exact input bytes, including line endings. Share the printed
SHA-256 through a trusted channel. The recipient can add `--sha256 HEX`
to the verification command, replacing HEX with that fingerprint. The
installed command `kivrenza-verify` is equivalent to running the checker.

By default the package excludes the CSV, program text and filenames.
It includes the CSV hash, group names, column names, counts, record
positions and means. Those can reveal individual values. For example,
three times 9 minus twice 10.5 recovers the removed value 6. Treat the
package as sensitive and inspect it before sharing.

For approved data only, a single-file option is available.

```sh
python kivrenza.py reversal.kvz --evidence complete.json --include-csv
python kivrenza_verify.py complete.json
```

This embeds every CSV column and record in reversible Base64, including
unrelated fields. There is no encryption. Nothing is sent by either tool.

## What the checker proves

The format `kivrenza.strict-mean-removal/1` records a strict comparison of
two means, a fixed reference and a target-only removal budget. Kivrenza
searches from zero removals upwards. The separate checker builds the
best surviving group at each size, starting with one survivor. It finds
the least removals needed to cross the reference and recomputes the
reported mean from retained source positions. Earlier equal records
are removed first. The input is unchanged.

A null minimum means no strict reversal was found within budget. In
that case removed lists the tested changes, not a successful reversal.
The first_tie field records the earliest tie on this path, if any.

Verification rejects duplicate JSON keys, inconsistent checksums, changed
CSV bytes and results that disagree with the independent calculation.
A self-contained checksum cannot authenticate the author. A person who
replaces both inputs and results can also replace the checksum. Compare
a trusted file fingerprint and inspect the comparison assumptions.

Only the removal-only CSV form shown in [Reversal](REVERSAL.md) is
supported. Replay reads the data into memory. Use trusted, size-appropriate
inputs. This format does not establish source quality or causal effects.
