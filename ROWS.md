# Which appointments took longer than planned?

Open **Rows** in the playground or run `python kivrenza.py rows.kvz`.
The bundled file has six durations in days. Set a target once, then use
column names directly inside the block.

```kivrenza
let target = 10

each "appointments.csv" {
    let extra = days - target
    reveal year
    reveal extra
    when extra > 0 {
        reveal "Over target"
    } otherwise {
        reveal "Within target"
    }
}
```

| Target | Over target | Within target | Rows over target |
| --- | --- | --- | --- |
| 10 | 3 | 3 | 1, 2, 5 |
| 12 | 2 | 4 | 1, 2 |

Exactly meeting the target counts as within it. Negative extra days mean
the appointment was earlier than the target. Change the first line and rerun.

## Account for measurement uncertainty

Suppose each recorded duration has normally distributed measurement error
with a standard deviation of one day. The following rule flags a row only
when the model gives it more than an 80% chance of exceeding the target.

```kivrenza
let target = 10
each "appointments.csv" {
    error : uncertain = 0 +/- 1
    let adjusted = days + error
    risk : probability = adjusted > target
    reveal risk
    when risk > 0.80 {
        reveal "Review"
    }
}
```

At 10 days the probability is 50%. At 12 days it is about 97.72%.

## Rules and limits

- Place a UTF-8 CSV beside the program. Use a simple filename such as waits.csv.
  Supply unique identifier headers and one to 10,000 numeric data rows.
  Blank cells, dates, text, scientific notation and ragged rows are rejected.
  Row numbers start at 1 after the header. An invalid row stops the run.
- Each row inherits earlier bindings and functions. Column names must be
  distinct from those names. Local bindings expire after the row. Declare
  functions and imports outside the block. Loops cannot nest. The 10,000
  function call budget applies to the entire program.
- The report stores calculated columns in memory. The CSV stays unchanged.
  Use reveal to choose displayed outputs. The playground previews 50 rows.
  JSON includes all input columns, derived values and decisions, even if
  omitted from the preview. Treat exports as copies of the underlying data.
- In a UTF-8 shell, run `python kivrenza.py rows.kvz --json > report.json`
  then `python kivrenza.py rows.kvz --verify report.json`. Verification includes
  the CSV byte hash. JSON tables and tallies use source line numbers as keys.
  Each tally counts true and false outcomes for one condition.
