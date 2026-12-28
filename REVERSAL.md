# What would reverse the result?

[Optional retention rule and version 2 evidence](RETENTION.md).

```text
use "reversal.csv"
group by year

claim faster {
    mean(days["2026"]) < mean(days["2025"])
}

challenge faster {
    allow removal
    budget 2 records
}

show first reversal
replay reversal
```

Run `python kivrenza.py reversal.kvz` or open Reversal in the playground.
The example uses synthetic waiting times. The 2025 reference is 10 days.
The 2026 target has 6, 9 and 12 days, averaging 9. Omitting record 3
(the six-day observation) leaves 9 and 12, averaging 21/2 or 10.5.
One removal is enough. This measures sensitivity. It provides no evidence
that record 3 is wrong or should be deleted.

## What Kivrenza guarantees in this mode

The left mean must initially satisfy the strict comparison. The right
mean stays fixed. A tie makes the original claim false but does not
reverse its direction. The search continues through ties and never
removes the last target observation. It reports the earliest tie on the
selected path, if any. If no strict reversal exists within budget, the
reported edits describe the attempted path only.

For a less-than claim, the largest mean attainable after k removals
comes from removing the k smallest target observations. Replacing any
removed larger value with a smaller retained one cannot decrease the
remaining sum. The denominator is fixed at that step. For greater-than
claims the argument reverses. Checking successive k establishes the
minimum. Equal values are ordered by input position. Other equally
small reversal sets may exist.

The engine retains target values and sorts them in memory. Replay
checks each position and value against a fresh copy and recomputes
the mean exactly. Positions are one-based data records in input order
excluding the header, including other groups. For databases, supply
stable ordering. Reordering records can change the witness.

## Verify a saved report

```sh
python kivrenza.py reversal.kvz --json > result.json
python kivrenza.py reversal.kvz --verify result.json
```

Use UTF-8 output. Verification recomputes the full result from the
program and source. A changed CSV hash or altered witness fails comparison.
This is a consistency check. It does not certify the origin of the data.
The JSON includes source positions and observed values. Review sensitivity
before sharing. Existing mixed-edit challenges retain their earlier
semantics, including ties as counterexamples.
