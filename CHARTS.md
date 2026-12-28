# Which sales support the leading region?

Run `python -m kivrenza_play` and select **Chart**. Use the mouse or Tab
and Enter to select a bar. The bundled example uses all six fictional
transactions in [sales.csv](sales.csv).

```kivrenza
take "sales.csv"
derive profit = revenue - cost

summarise by region {
    total = sum(profit)
}
rank total descending

visualise total by region
highlight unstable
show evidence
```

North leads with 1250. Its two sales contributed 550 and 700. Without
row 4, North would have 550 and South would lead with 1150. Select
South to see its own source rows, 2 and 5. Change descending to
ascending to check which region has the smallest total.

## Reading the chart

- **visualise** plots one summary measure by the grouping column.
  Use it after summarise, optionally after rank. If ranked, plot the
  same measure. The chart can end the program. A final reveal also works.
- **highlight unstable** requires rank and at least two groups. It runs
  the [first-place deletion test](RANKING.md). An amber leader with a
  sensitivity message means one or more deletions change or prevent
  comparison. A tie displays a separate message. Lower positions are
  not tested. Omit this statement to skip the automatic test.
- **show evidence** displays the selected group's source row numbers.
  Connected tables include corresponding lookup rows. Row 1 follows
  each header. Omitting the statement hides the row lists in the view.
  JSON reports still contain source references.
- If both optional statements are used, put highlight before show.

All pages share one scale including zero. Negative values extend left.
The bar lengths are approximate. The labels retain exact values, including
fractions. For more than 12 groups use Previous and Next. The terminal
version uses 36 scale units and prints exact values alongside the bars.

## Check the report

In a UTF-8 shell run

```sh
python kivrenza.py chart.kvz --json > chart.json
python kivrenza.py chart.kvz --verify chart.json
```

The JSON stores the chart configuration in pipeline.chart, signed bar
widths in pipeline.rows and any first-place analysis in pipeline.ranking.
Selecting a different bar changes only the local display.
