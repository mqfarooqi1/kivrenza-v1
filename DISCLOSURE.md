# Selective disclosure (0.59)

Share a subset of a verified evidence collection without distributing
every member, its program, or its input anchors. This is member-level
selective disclosure, not field-level redaction.

## Owner walkthrough

First build the example collection using
[the collection walkthrough](COLLECTIONS.md). The example has a grouped
baseline, a sensitivity analysis and independent series provenance.

Commit after independently replaying every member:

```sh
python kivrenza_disclosure.py commit review.json review.private-key.json --input observations=reversal.csv --input question=collection_question.kvz --input model=expression_history.kvz
```

This prints a new, randomised commitment root. Keep the original
collection and **private salt key** confidential. Save the root in a
trusted location, or send it to the intended reviewer through an
independently authenticated channel. A different commitment to the same
collection has a different root.

Select the sensitivity analysis only:

```sh
python kivrenza_disclosure.py select review.json review.private-key.json review.disclosure.json --member sensitivity
```

Repeat `--member ID` to disclose more approved members under the same
root. The selection operation needs the collection and private key,
not the original source or CSV files. For the same commitment and member
set, the disclosure bytes are deterministic.

## Reviewer walkthrough

Receive the disclosure, selected original input files and the root by a
trusted independent channel. Substitute the actual 64-character
lowercase hex commitment root for HEX:

```sh
python kivrenza_audit.py review.disclosure.json --root HEX --input observations=reversal.csv --json
```

Or use:

```sh
python kivrenza_disclosure.py verify review.disclosure.json --root HEX --input observations=reversal.csv
```

The example has one disclosed, independently replayed removal claim and
two withheld members. It requires only the original CSV; the hidden
baseline program and series model are not required. The sensitivity
member's hidden dependency is reported as `depends_on: null`, not
an empty list. If baseline and sensitivity are both disclosed, the
dependency opening can be verified without revealing the hidden series.
If all members are disclosed, all dependency openings are required.
Installed command: `kivrenza-disclosure`.

## Commitment scheme and verification

The owner fully verifies the original collection before creating the
private `kivrenza.disclosure-key/1` document. Each member has two
independent 256-bit random salts from Python's secure random generator:
a leaf salt and a dependency-list salt. A leaf commits the original
member evidence and metadata (except dependency IDs), its required input
anchors, and a separately salted commitment to the exact dependency list.
SHA-256 uses distinct domain tags for leaves, dependencies, internal
nodes, padding, and the root. Leaves follow canonical member-ID order.
The binary tree is padded deterministically to a power of two; the root
also commits the member count. Proofs include the position and sibling
hashes, with direction derived from the position.

The `kivrenza.evidence-disclosure/1` document carries complete evidence
bytes and input anchors for selected members, their leaf salts,
membership paths and (where all dependencies are selected) dependency
openings. It omits hidden member documents, IDs, non-shared input anchors,
private collection fingerprint and unrevealed salts. No local file paths
are supplied by the view.

Verification requires the independently trusted root, not merely the
self-reported root in a disclosure. It checks membership proof paths,
indices, count, canonical envelope, selected evidence integrity and
opened dependency commitments before replaying the selected evidence.
It enforces exact input bindings and shared input fingerprints.
A bad member rejects the entire disclosure. The result
`kivrenza.disclosure-audit/1` explicitly records:

* disclosed and withheld member counts, and whether disclosure is complete;
* independently replayed, counted claims and per-member coverage;
* whether each dependency list was opened, including unknown lists;
* selected input anchors and the trusted commitment root.

Opening a dependency establishes the committed declared edge, not proof
of computational dataflow. One can omit an opening in a partial view,
which reduces reported coverage. A verifier does not infer any fact
about the correctness of hidden members from their sibling hashes or
a trusted root. Optional `--sha256 HEX` additionally checks a separately
trusted disclosure-file fingerprint.

## Privacy boundary

The commitment does not authenticate its creator; trust the root by an
independent means. Salts minimise guessing attacks on unrevealed leaves
when the private key remains confidential; this is not encryption,
a zero-knowledge proof, anonymisation, or differential privacy. The
member count and positions are visible, and repeated disclosures using
the same root can be correlated. Opened leaves expose complete
member evidence, including exact statistics, labels, selected formulas,
row positions, module filenames, fingerprints and logical input IDs.
Review those details before release. The original inputs for a
selected member still need to be shared under suitable controls.
A withheld input might also be shared by a disclosed member and thus
be visible. An unopened dependency list is unknown, and neither hidden
members nor their input data quality are verified by partial replay.

The private key stores every member ID and salt, and the original
collection fingerprint. Do not send it to a reviewer. Key creation uses
exclusive file creation and owner-only permissions on POSIX; on Windows
the containing directory's inherited permissions apply. The key is not
encrypted. The example output filenames are ignored by Git as a
convenience, not a security control. All output creation refuses to
overwrite existing files.

Bounds: at most 32 members, 4 MB per member, 12 MB aggregate decoded
evidence, 18 MB collection source, 20 MB disclosure and 32 KB key. The
underlying standalone verifiers retain their own limits. To verify
without installing Kivrenza, copy the trusted collection/audit/three
replay modules described in [Collections](COLLECTIONS.md) and
`kivrenza_disclosure.py`, and use Python 3.10+.
