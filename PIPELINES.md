# Which region earned the most profit on large sales?

[Stream grouped CSV summaries and use reveal totals](SCALING.md).

[Profile retained rows and inspect diagnostic evidence](PROFILE.md).

[Validate by group or over time](VALIDATION.md).

[Train and evaluate a binary classifier](LEARN.md).

[Compare monthly forecasting models](FORECAST.md).

[Compare exposure groups and test sensitivity](INVESTIGATE.md).

[Set a probability requirement for a goal](RISK.md).

[Find a feasible target with achieve](GOALS.md).

[Change assumptions with simulate and compare the results](SIMULATE.md).

[Check input data with expect and quarantine](CONTRACTS.md).

[Chart a grouped measure and inspect its evidence](CHARTS.md) in the Chart example.

[Explain a ranking and test first place](RANKING.md) in the Stability example.

[Connect two CSV files with a checked relationship](CONNECT.md) in the Connect example.

[Work with dates, text and missing values](VALUES.md) in the Tickets example.

Open **Sales** in the playground or run `python kivrenza.py sales.kvz`.
The bundled [sales.csv](sales.csv) contains six fictional transactions.

```kivrenza
take "sales.csv"

keep revenue > 1000
derive profit = revenue - cost

summarise by region {
    total = sum(profit)
    average = mean(profit)
}

rank total descending
reveal
```

| Region | Total profit | Average per retained sale | Source rows |
| --- | ---: | ---: | --- |
| North | 1250 | 625 | 1, 4 |
| South | 1150 | 575 | 2, 5 |
| West | 620 | 620 | 6 |

Row 3 has revenue of exactly 1000, so the strict comparison excludes it.
North leads on total profit. Change `rank total descending` to
`rank average descending` and West moves ahead of South.
Remove the keep line and West's total becomes 1120, with an average of 560.

## Writing a pipeline

1. Start with one `take` and a double-quoted sibling CSV filename. Use
   UTF-8 and unique identifier headers. Buffered plans accept at most 10,000 data rows. The
   playground accepts an uploaded CSV up to 2 MB. Use simple filenames
   containing letters, digits, spaces, underscores, dots or hyphens.
2. Repeat `keep` and `derive` in the order you want them evaluated.
   Numeric comparisons accept a single strict > or <. Expressions support numeric
   columns, decimals, parentheses and +, -, *, /. A derived name must be new.
   A filter can exclude zero denominators before division.
3. Optionally `summarise by` one column. Name one measure per line inside
   braces. Choose sum, mean, median, min or max on one numeric column.
   Source labels retain their spelling, so 001 and 1 are distinct groups.
   Empty group labels are rejected. After grouping only the group key and
   measures remain. Groups initially follow first appearance.
4. Optionally `rank` one numeric column ascending or descending. Ties
   preserve the previous order. End with `reveal` or a visualise block.
   The playground displays up to 100 results. Export JSON for the rest.

Arithmetic uses exact fractions. A result such as 1/3 is displayed as a
fraction. Empty or nonnumeric cells in numeric operations produce an error
with the source row and column. An empty result retains its column names.
Use the separate [each syntax](ROWS.md) for uncertainty and conditional
messages. Pipeline expressions do not yet call user-defined functions.

## Checking a result

Row numbers start at 1 after the header. The report lists source row
numbers for each result, plus row counts before and after each step.
A summary is recorded at its closing brace. Use a UTF-8 shell to run

```sh
python kivrenza.py sales.kvz --json > sales.json
python kivrenza.py sales.kvz --verify sales.json
```

Verification checks the program and complete CSV byte hashes, including
filtered-out data. JSON contains all output values. Without grouping,
this includes all retained input fields. The original CSV is unchanged.
