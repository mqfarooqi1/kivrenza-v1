# Did the same people improve?

Run `python kivrenza.py paired.kvz` with the [synthetic visits](paired.csv).

```kivrenza
from "paired.csv"
follow people by patient_id
compare mean days by year between 2025 and 2026
lower is better
show who improved
challenge the conclusion by removing up to 2 people
retain at least 2 people
```

The first period is the baseline. The program averages repeat visits for
each person in each period, subtracts baseline from follow-up, then averages
those differences. Each matched person gets one vote. Choose `higher is better`
for outcomes such as scores. This changes the interpretation, not the arithmetic.

| Person | 2025 | 2026 | Change |
|---|---:|---:|---:|
| A | 10 | (1 + 3) / 2 = 2 | -8 |
| B | 8 | 6 | -2 |
| C | 7 | 9 | +2 |
| D | 5 | 5 | 0 |

E appears only in 2025 and F only in 2026. Both are counted separately
and excluded from the mean. The matched mean change is -2 days. Removing
A from both years yields a tie. Removing A and B yields +1 day. With
`retain at least 3 people` only the tie is reachable. The default floor is
one. An initial tie has no direction to reverse.

## How to audit the result

For a decrease, removing the smallest changes maximises the remaining
mean at every removal count. For an increase, remove the largest. The
runtime then recomputes both period means for the survivors. JSON edits
identify pairs by one-based position in sorted matched ID order. Tied
changes use that order. The reported tie is the first on this search path.

Omit `show who improved` to suppress the improved ID list. Keep reports
private. IDs must be exact, nonblank and unpadded. Period labels are
unquoted single tokens. Use CSV or pass rows in period, value, ID order.

```sh
python kivrenza.py paired.kvz --json > paired-report.json
python kivrenza.py paired.kvz --verify paired-report.json
```

This reruns the same engine. The result describes matched people only. Missing follow-up
can bias that group, and a reversal threshold does not establish causation.

## Standalone verification

Try the [detached example](paired.evidence.json) with Python 3.10 or later.
The reviewer needs the checker, the package and the exact CSV bytes.

```sh
python -I -S kivrenza_verify.py paired.evidence.json --csv paired.csv
```

To create a fresh package from a program with its CSV alongside it, run

```sh
python kivrenza.py paired.kvz --evidence review.json
python -I -S kivrenza_verify.py review.json --csv paired.csv
```

The checker reads the declared comparison and rebuilds the cohort. It
constructs survivor sets starting at the smallest allowed size, checking
the best remaining change at each size. In this example it verifies the
original change of -2 days, a tie after one removal, and +1 day after
removing pairs 1 and 2. An initial tie produces no removals. If reversal
is infeasible the removed list describes the final tested scenario.

The format `kivrenza.paired-mean-removal/1` covers the aggregate result and
ordered pair positions. It omits the optional improved ID list even when
the program displays it. Pair numbers can still be linked to the source.
Using `--include-csv` embeds the entire input, including identifiers and
unrelated columns. Only use that option when sharing all rows is appropriate.

A successful check confirms the calculations for the supplied data and
rules. Review the comparison against the intended question. To detect
replacement of the whole package, pass `--sha256` with a trusted fingerprint
obtained separately. The internal checksum alone cannot establish authorship.
