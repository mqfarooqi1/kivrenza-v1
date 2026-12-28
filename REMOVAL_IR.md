# Preview a comparison before touching the data

Run these commands from the repository root with Python 3.10 or later.

```sh
python kivrenza.py people.kvz --ir
python kivrenza.py paired.kvz --ir
```

Both examples remove people. The first keeps the reference year fixed
and gives each target visit equal weight. The second removes the same
person from both years and gives each matched person equal weight.
Check the mode and weighting before deciding which question to run.

## Reading the plan

The experimental JSON schema `kivrenza.removal/1` describes the same frozen
plan used during execution. It reads the program only. It cannot tell
whether columns exist or enough people are present. File paths and column
names can be sensitive even when no rows are included.

| Field | Interpretation |
|---|---|
| mode | fixed-reference or paired |
| start, end | Reference and target for fixed comparisons, baseline and follow-up for paired comparisons |
| operator | For a fixed comparison, compare end against start |
| better | Whether lower or higher values mean improvement in a paired comparison |
| show | Whether execution will list improved IDs |
| columns | Input order for row and SQLite adapters |
| unit | What one removal costs, in records or people |
| limit, floor | Maximum removals and minimum survivors |
| explicit_floor | Whether the author wrote a retention rule, including an explicit one |

## Writing a challenge

After a fixed comparison, write `challenge faster by removing up to 2 people`
and then `identify people by patient_id`. For a paired comparison, declare
the ID with `follow people by patient_id` before the comparison and write
`challenge the conclusion by removing up to 2 people`. Both can end with
`retain at least 2 people`. A record challenge uses records throughout
and omits the ID declaration. Singular person and record also work.

The short forms share a parser for removal and retention. The expanded
block syntax retains its existing parser and produces the same plan as
its short equivalent. Source errors in the shared clause carry line
numbers and suggested repairs.

| Code | Repair |
|---|---|
| R101 | Supply a nonnegative whole removal budget with the correct unit |
| R102 | Identify people using a column distinct from the group and measurement |
| R103 | Retain a positive whole count using the budget unit |
| R104 | End the program after retention |

Use `--inspect` for the wider language. Models, mixed edits, ordinary
questions and pipelines do not yet have this intermediate representation.
Existing .kvz files and commands remain unchanged.
