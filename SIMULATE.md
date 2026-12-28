# What if revenue rises faster than cost?

Open **What if** in the local playground or run `python kivrenza.py simulate.kvz`.
The six fictional records in [sales.csv](sales.csv) stay unchanged.

```kivrenza
take "sales.csv"
derive profit = revenue - cost

simulate {
    revenue rises 10%
    cost rises 5%
}

compare with original
explain difference
visualise impact
```

| Total | Original | Scenario | Change |
| --- | ---: | ---: | ---: |
| Revenue | 9300 | 10230 | +930 |
| Cost | 5780 | 6069 | +289 |
| Profit | 3520 | 4161 | +641 |

Profit increases by about 18.21%. Choose row 2 to see its contribution.
Revenue increases by 210 and cost by 60, leaving 150 more profit.
Try changing rises to falls on the revenue line. Profit falls by 1219.

## Writing a scenario

1. Start with take. You can connect a lookup, apply a contract, fill
   missing input values and filter the rows. Complete any fills before
   the first derive.
2. Define a numeric result with derive. The last derived column is the
   measure. Kivrenza compares its sum across the retained rows. Earlier
   derived columns are recomputed in order for each scenario.
3. Use one simulate block with one or more distinct numeric input columns.
   A rise of 10% multiplies the original value by 1.10. A fall of 5%
   multiplies by 0.95. Rates may contain decimals. Falls cannot exceed
   100%. Negative inputs keep the same multiplier convention.
4. Write compare with original. Optionally add explain difference and
   visualise impact in that order. A final reveal is optional.

The comparison uses the original set of rows. Filters, contracts and joins
are not rerun under changed values. Simulate comes before any grouping
and ends the pipeline. Use a separate program for ranked group summaries.
The relative percentage is omitted when baseline profit is zero or negative.

## When two inputs interact

Explain difference changes one input at a time and leaves the others at
their original values. Interaction is the combined change minus the sum
of those separate effects. For example, if price is 10 and quantity is
20, the original product is 200. Increasing price by 10% adds 20 alone.
Increasing quantity by 5% adds 10 alone. Together they produce 231,
including an interaction of 1. These are consequences of the formula
and supplied assumptions. They do not establish causation or forecast
how likely the scenario is.

## Verify a scenario

In a UTF-8 shell run

```sh
python kivrenza.py simulate.kvz --json > scenario.json
python kivrenza.py simulate.kvz --verify scenario.json
```

The report contains original pipeline rows plus pipeline.simulation,
including the signed rates, exact totals and a comparison keyed by source
row. Fractions retain their exact values in JSON. Editing a percentage
invalidates a saved report. Treat exports as copies of the source data.
