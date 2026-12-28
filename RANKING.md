# Would one missing sale change the winner?

Open **Stability** or run `python kivrenza.py ranking.kvz`. This example uses
all six rows of [sales.csv](sales.csv), including the sale worth 1000.

```kivrenza
take "sales.csv"
derive profit = revenue - cost

summarise by region {
    total = sum(profit)
}
rank total descending
explain ranking
test stability
reveal
```

North earns 550 + 700 = 1250. South earns 900 + 250 = 1150. West earns
500 + 620 = 1120. North leads South by 100.

| Sale removed | North | South | West | Winner |
| --- | ---: | ---: | ---: | --- |
| 1 | 700 | 1150 | 1120 | South |
| 2 | 1250 | 250 | 1120 | North |
| 3 | 1250 | 1150 | 620 | North |
| 4 | 550 | 1150 | 1120 | South |
| 5 | 1250 | 900 | 1120 | North |
| 6 | 1250 | 1150 | 500 | North |

North keeps first place in four of six checks. Row 4 has the biggest
adverse effect. Removing it turns a lead of 100 into a deficit of 600.
These checks describe the supplied data. Four out of six is not a
probability of winning on future sales.

## Use the two statements

After `summarise by`, rank a named sum, mean, median, min or max.
Use at least two groups. Lower scores win for ascending rankings.

- `explain ranking` shows the first two scores, source counts and gap.
- `test stability` includes that explanation and checks each retained
  source row once. It tests the original leader against the strongest
  remaining rival. Lower positions can change even when first place is stable.
- When using both statements, put the explanation first. End with reveal.

A first-place tie has no unique leader, so testing stops with status tied.
A deletion can preserve the lead, produce a tie, give a rival the lead,
remove the leader or leave no rival. Only the first outcome counts as
retained. The smallest comparable margin excludes cases without both
a leader and a rival. Equal worst margins use the earliest source row.

## How much would one value need to change?

For sums and means, the report also gives one smallest absolute change to
a single aggregate input that would tie first place. Changing the profit
on row 1 by -100 is enough here. For means, moving a group score by one
unit takes a change equal to its row count in one observation. A small
third-place group can therefore be the easiest challenger to move.

The calculation allows fractional changes and holds group membership,
filters and all other values fixed. It does not rerun earlier transformations
or estimate measurement uncertainty. After a connect, deletions refer to
source rows, not entire lookup records.

Run `python kivrenza.py ranking.kvz --json` for the machine-readable
`pipeline.ranking` report, including all five outcome counts for a unique
leader, affected source rows and the worst comparable case when available.
