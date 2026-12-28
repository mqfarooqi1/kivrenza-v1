# Forecast monthly revenue

Open **Forecast** in the playground or run `python kivrenza.py forecast.kvz`.
The [synthetic monthly series](monthly_sales.csv) runs from January 2019
through December 2025. Choose a projected month using the chart or menu.

```kivrenza
take "monthly_sales.csv"
observe revenue over month

detect trend
detect seasonality
identify anomalies

forecast next 12 months {
    confidence 95%
}

explain forecast
visualise future
```

The annual trend model projects 1409.26 for January 2026. Its nominal
95% prediction band runs from 1379.73 to 1438.79. This is a range for
one future monthly value. It does not cover the whole year jointly.

## How Kivrenza selects a model

Each historical forecast uses observations strictly before its first
predicted month. Kivrenza refits four models at every forecast start, then
compares mean absolute error across all starts and horizons.

| Model | Prediction rule | Sample validation error |
| --- | --- | ---: |
| Last | Repeat the latest value | 85.969 |
| Trend | Fit a straight line | 51.522 |
| Annual | Repeat the latest 12 months | 80.342 |
| Annual trend | Fit one slope and separate monthly intercepts | 18.020 |

The smallest error wins. Ties use table order. These errors guide selection
and are not independent estimates of the chosen model's future accuracy.
The final forecast refits the winner on all available observations.

## What the bands mean

For N observations Kivrenza reserves two consecutive windows, each the
smaller of 60 months and floor((N - 24) / 2). The first selects the
model. The second supplies historical errors for the winning method.
Forecast starts advance one month and must fit a full horizon inside
their window. For this example selection ends June 2023. The calibration
window starts July 2023 and provides 19 forecasts at each horizon.

For each horizon, sort the absolute errors. With m errors and nominal
fraction p, use rank ceil((m + 1) times p), counting from one. Add and
subtract that error from the forecast. At 95% the example uses the
largest error. At 99% the required rank is unavailable. Kivrenza displays
the largest error and warns. Overlapping forecast windows, serial dependence
and changing patterns mean actual coverage can differ from the label.
The bands can cross zero and are not constrained to positive values.

## Reading the diagnostics

- **detect trend** reports a separate full-history linear slope per month.
- **detect seasonality** checks whether the best annual model beats the
  best nonannual model. This comparison is descriptive.
- **identify anomalies** compares each year-on-year change to the median
  of the preceding 12 to 24 changes. It flags absolute deviations above
  3.5 times 1.4826 times the median absolute deviation. When that deviation
  scale is zero, any departure is flagged. One unusual value can also
  affect the comparison twelve months later. Flags never remove records.
- **explain forecast** shows model scores. **visualise future** adds the
  last 36 observed months, forecasts and bands in the playground.

## Input limits and verification

Use one numeric observation per YYYY-MM month. Rows are sorted by date.
Duplicates, missing months and nonnumeric values stop execution. Prepare
the rows before observe. The forecast ends the pipeline. Keep optional
diagnostics in the order shown. Use a horizon H of 1 to 24 months and a
whole percentage from 50 to 99. At least 46 + 2H consecutive months
are required, including 70 months for a 12-month forecast.

In a UTF-8 shell run

```sh
python kivrenza.py forecast.kvz --json > forecast.json
python kivrenza.py forecast.kvz --verify forecast.json
```

The report includes the retained input rows and pipeline.forecast.
Verification checks reproducibility of this calculation on the same data.
