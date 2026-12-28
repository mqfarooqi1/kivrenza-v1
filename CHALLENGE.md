# Challenge a mean comparison

Kivrenza 0.6 adds a second ending for CSV claims. This page extends the
[0.4 grammar](SPEC.md). The original breakpoint form remains supported.

## Try it

```kivrenza
use "sensitivity.csv"
group by year
claim faster {
    mean(days["2026"]) < mean(days["2025"])
}
challenge faster {
    missing between 0 and 22
    measurement error up to 3
    allow removal
    budget 5 records
}
```

    python kivrenza.py challenge.kvz
    python kivrenza.py challenge.kvz --json > report.json
    python kivrenza.py challenge.kvz --verify report.json

The reference waits are 18 and 22. Their average is 20. The target
contains 0, 17 and 20. The smallest counterexample costs two edits.

| Step | Target observations | Mean | Below 20? |
|---|---|---:|---|
| Initial | 0, 17, 20 | 37/3 | Yes |
| Remove one zero | 17, 20 | 18.5 | Yes |
| Correct 20 to 23 | 17, 23 | 20 | No |

No single edit works. Removing zero closes 20 of the initial 23 total
days of margin. Any correction closes at most 3. Inserting a wait of
22 closes only 2. The upper bound of 22 applies only to new observations.

## Grammar and limits

```ebnf
challenge = "challenge" name "{"
            "missing" "between" signed "and" signed
            "measurement" "error" "up" "to" signed
            "allow" "removal"
            "budget" integer "records" "}"
```

Replace the entire breakpoint clause with this block. All lines are
required, in order. The name must match the claim. Both statistics
must be mean. The budget and error are nonnegative. Bounds are inclusive
and ordered. CSV whitespace and decimal rules apply.

The right group remains fixed. In the left group, each insertion,
correction or removal costs one unit. New observations cannot be
edited again. Each original can be corrected once in either direction
or removed, never both. At least one original must survive. Corrections
have no absolute floor or ceiling, so choose bounds appropriate to your
data. A tie fails a strict comparison. The search minimises edit count,
not total numerical displacement. It returns one optimal witness.
These are hypothetical sensitivity scenarios. They cannot establish
that a record was incorrect or that missing records actually exist.

## Why the minimum is exact

Let b be the reference mean, S the target sum and n the target count.
Set s to 1 for < and -1 for >. The claim holds exactly when the margin
s(bn - S) is positive. Even when n changes, each change contributes a
fixed reduction in this margin.

| Action | Largest possible reduction |
|---|---|
| Insert y | s(y - b), using the high endpoint for < and low for > |
| Correct a value | Maximum allowed absolute error |
| Remove x | s(b - x) |

For each original, choose its larger reduction, preferring correction
on ties. If every original prefers removal, reserve the row with the
smallest removal benefit for correction or retention. Any feasible
choice retaining another row can exchange it for this one without
reducing the gain. Add up to the budget in endpoint insertions.
Discard zero and negative benefits. The k largest remaining gains are
therefore feasible and attain the greatest possible margin reduction
for at most k edits. The first prefix reaching the initial margin is
optimal. No floating-point threshold or sampling is involved.

Equal values are grouped. The solver sorts at most one entry per distinct
value plus a reserved correction and an insertion batch. Large budgets
do not allocate a row per edit. For u distinct values the search takes
O(u log u) comparisons and O(u) extra storage, excluding input parsing
and the cost of exact arithmetic.

## Read and reproduce the result

- minimum is zero if already false, null if no allowed change within
  budget breaks the claim, otherwise the first failing count.
- edits is a numbered map of compressed changes. Read keys in numeric
  order. Each value identifies the original value or insertion value.
  A correction also has a to field. Counts include duplicates.
- current is the replayed mean. On success, previous is the mean one
  edit earlier. previous_margin is positive and remaining_margin is
  nonpositive. On a surviving claim, edits describes the strongest
  attempted margin reduction, which can use less than the budget.
- Kivrenza checks the final mean by replaying the edits against counts.
  Verification recomputes the full report and compares parsed JSON,
  including raw program and CSV hashes. Even changed line endings can
  invalidate it. Save JSON as UTF-8. Exit code 2 signals invalid input
  or mismatch. Verification is a reproducibility check, not a signature.
- Reports contain observed values. Review sensitivity before sharing.

The [Python, SQLite and R interfaces](INTEROP.md) accept this form.
For a saved report use the CLI with original files. Across adapters,
compare evidence_sha256, since raw input bytes can differ.
