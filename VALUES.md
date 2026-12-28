# How long did completed tickets take?

Run `python kivrenza.py tickets.kvz` or select **Tickets** in the playground.
The five fictional tickets in [tickets.csv](tickets.csv) include an open
ticket, an unnamed team and different spellings of North.

```kivrenza
take "tickets.csv"
keep closed is present
fill team with "Unassigned"
derive unit = upper(trim(team))
derive duration = days_between(opened, closed)

summarise by unit {
    average = mean(duration)
}
rank average descending
reveal
```

| Team | Average days | Input rows |
| --- | ---: | --- |
| SOUTH | 5 | 5 |
| NORTH | 3 | 1, 2 |
| UNASSIGNED | 1 | 4 |

The first North ticket crossed 29 February 2024 and took two days.
The other took four. The average is three days. Row 3 has no closing
date and is excluded before date calculation. Row 4 remains in the
analysis under a replacement label. This describes completed work only.

## Rules for CSV pipelines

- `keep closed is missing` selects blank or whitespace-only cells.
  `is present` selects the rest. Zero, NA and null are ordinary values.
- `fill team with "Unassigned"` replaces blanks only. A numeric
  replacement such as `fill cost with 0` is also supported. Each fill
  stage in the JSON report records the changed row numbers, starting at
  one after the header. The input file is unchanged.
- `trim`, `upper` and `lower` accept a column or another text transform.
  Use `keep unit == "NORTH"` or `keep unit != "NORTH"` after deriving
  unit for exact, case-sensitive comparisons. Double-quoted text accepts
  JSON escapes. A # inside the quotes is literal.
- `days_between(opened, closed)` returns the second date minus the first
  in calendar days. Dates use YYYY-MM-DD. Same-day tickets return zero.
  Reversed dates yield negative values. Invalid dates stop the pipeline
  with a source row and column. Timestamps and time zones are unsupported.

These operations apply inside take pipelines. Dates are parsed when
days_between runs. No global date type or automatic missing marker inference
is applied. Numeric operations still reject untreated blank cells.

## Inspect open tickets separately

```kivrenza
take "tickets.csv"
keep closed is missing
reveal
```

This returns row 3. Use it alongside the completed-ticket averages to
check how many unresolved tickets were left out.
