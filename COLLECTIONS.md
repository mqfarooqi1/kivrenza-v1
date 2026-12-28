# Portable evidence collections (0.58)

To share only approved members, create a [selective disclosure](DISCLOSURE.md) instead of distributing the full collection.

A collection combines independently replayable evidence into one canonical,
detached file. Each member retains the original exact evidence bytes.
The reviewer supplies original inputs explicitly under logical IDs.
Collections are not ZIP archives, do not invoke the Kivrenza interpreter, do not
extract files and do not resolve paths from collection metadata.

## Walkthrough

From the repository root, generate the three example evidence files:

```sh
python kivrenza.py collection_question.kvz --comparison-evidence comparison.review.json
python kivrenza.py reversal.kvz --evidence removal.review.json
python kivrenza.py expression_history.kvz --provenance series.review.json
```

The trusted, local [pack manifest](collection.manifest.json) declares
three members. The baseline comparison and sensitivity analysis refer to the
same logical CSV `observations`; the sensitivity member declares that its
audit should occur after baseline. Series provenance is an independent member.

The manifest format is:

```json
{
  "members": [
    {
      "id": "baseline",
      "file": "comparison.review.json",
      "bindings": {"program": "question", "csv": "observations"},
      "depends_on": []
    },
    {
      "id": "sensitivity",
      "file": "removal.review.json",
      "bindings": {"csv": "observations"},
      "depends_on": ["baseline"]
    },
    {
      "id": "series",
      "file": "series.review.json",
      "bindings": {"program": "model"},
      "depends_on": []
    }
  ]
}
```

Pack only after independent verification of every member:

```sh
python kivrenza_collection.py pack review.json --manifest collection.manifest.json --input observations=reversal.csv --input question=collection_question.kvz --input model=expression_history.kvz
```

Verify using the unified audit command (or the collection command's
`verify` subcommand):

```sh
python kivrenza_audit.py review.json --input observations=reversal.csv --input question=collection_question.kvz --input model=expression_history.kvz --json
```

Installed command: `kivrenza-collection`. The example verifies three
members containing five counted claims (not necessarily independent or
unique). File names and directory locations may change, but their bytes
and required imported modules must match. Provide precisely the input IDs
expected by the collection; missing, extra or duplicate bindings fail.

## What is checked

* Canonical collection envelope and SHA-256 integrity.
* The exact bytes, format and SHA-256 of every member evidence file.
* Independent replay of every member using its original verification
  algorithm; any failure rejects the whole collection.
* One exact fingerprint per logical input ID shared by multiple members
  (including a program's imported module fingerprints).
* Valid member IDs, consistent binding types and an acyclic, complete
  declared dependency graph. Replay follows stable topological order.
* Explicit per-member coverage, including whether source program
  verification is available. A CSV-only member does not attest a program.

Packing is deterministic for the same member bytes, IDs, bindings and
dependency graph regardless of declaration order. The collection stores
the evidence bytes in Base64, not paths to source evidence files. The
trusted pack manifest is local instructions only, not part of the output.
Original inputs are not embedded. Use `--sha256 HEX` when verifying to
require an independently trusted whole-file fingerprint.

The `kivrenza.evidence-collection/1` envelope contains the logical input
anchors, members and collection digest. The verifier reconstructs these
from independent replay rather than merely trusting checksums. Its result
`kivrenza.collection-audit/1` includes a total member/claim count, ordered
per-member audit results, exact input anchors, coverage and a verified flag.
The aggregate `program_verified` is true only if every member verifies
source; inspect individual coverage for details.

## Boundaries and privacy

Declared dependency edges express the user's review order. They do **not**
prove that one analysis consumed another's output or that a causal
relationship exists. Shared IDs prove equal input fingerprints for those
replays, not atomic filesystem snapshots. Imported module paths remain
subject to the existing series source verifier.

The format rejects nested collections and evidence containing an embedded
CSV. However, evidence may expose group labels, exact statistics, row
positions, expressions, module names and uncertainty coefficients, and
logical IDs may themselves be sensitive. Base64 is reversible, not encryption
or anonymisation. Inspect individual evidence before sharing; the collection
does not redact it. No source authenticity, author identity or data quality
is guaranteed by checksums. Coordinated replacement of inputs and evidence
requires independently trusted fingerprints to detect.

Bounds: up to 32 members, 4 MB per member, 12 MB aggregate decoded evidence
and an 18 MB collection envelope. The underlying replay modules retain
their own limits. Collections are verified in memory and each member is
replayed separately. Export refuses to overwrite existing files. The repository ignores the four
example output filenames to reduce accidental commits; this is not a privacy
control for other output paths.
Standalone verification needs the trusted files `kivrenza_collection.py`,
`kivrenza_audit.py`, `kivrenza_verify.py`,
`kivrenza_comparison_verify.py` and `kivrenza_provenance_verify.py`,
and Python 3.10 or later; it does not need Kivrenza or third-party packages.
