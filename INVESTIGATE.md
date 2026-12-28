# Did reminders help people finish a task?

Select **Investigate** or run `python kivrenza.py investigate.kvz`. The
[synthetic data](reminders.csv) contain 20 records. The word affects
states the question. The output measures an association.

```kivrenza
take "reminders.csv"

investigate reminder affects completed
consider history

compare observed with alternative
explain assumptions
test sensitivity
visualise evidence
```

| User history | No reminder | Reminder | Gap |
| --- | ---: | ---: | ---: |
| New | 0 of 2 | 2 of 8 | +25 pp |
| Returning | 6 of 8 | 2 of 2 | +25 pp |
| All records | 6 of 10 | 4 of 10 | -20 pp |

Half of all users completed the task. More new users received reminders.
The raw comparison puts more weight on these lower-completion users in
the reminder group. To compare like mixes, apply the same 50% new and
50% returning weights to both groups. The standardised rates are 37.5%
without a reminder and 62.5% with one. Their difference is +25 percentage
points (pp). The analysis cannot determine the outcome for an individual
under a different exposure.

## Before interpreting the comparison

Both exposure and outcome must contain only 0 and 1. Use consider with
one or more distinct, comma-separated pre-exposure fields. Kivrenza uses
exact combinations of their values as categories. A continuous age
column can create many groups with only one exposure level. Choose
meaningful categories before analysis. Missing values stop the analysis.

To interpret the two standardised rates as potential population outcomes,
you need credible assumptions. Check that the exposure is well defined,
one participant does not affect another, and each group has both exposure
levels. Check that no unmeasured common causes remain after adjustment.
Avoid conditioning on consequences of the exposure or common effects of
other variables. Consider measurement error and selection into the sample.
The program checks observed overlap. It cannot verify the other assumptions.

Insert `keep reminder > 0` after take. With no unexposed users, Kivrenza
withholds the adjusted estimate. For missing comparison cells it substitutes
0 and 1 in the least and most favourable directions to bound the contrast.
These bounds are not confidence intervals.

## Test the result

- **explain assumptions** lists the conditions to review.
- **test sensitivity** removes each retained record once and recomputes
  the group weights and rates. This example ranges from +19.92 to +26.69 pp.
  Deletions that lose overlap are counted separately. A narrow range
  alone cannot establish causation or quantify sampling uncertainty.
- The bias slider subtracts a hypothetical additive bias from the gap.
  At +25 pp the example reaches zero. This is arithmetic on an assumed
  bias, not an estimate of how much confounding exists. The slider changes
  only the display.
- **visualise evidence** compares the rates and lets you inspect counts
  for each adjustment group. The smallest arm has just two observations
  here. Treat the result as a teaching example.

Place investigate after any input preparation and before aggregation.
The compare line is required. The three optional lines follow the order
above. A final reveal is optional. The report ends the pipeline.

## Verify

In a UTF-8 shell run

```sh
python kivrenza.py investigate.kvz --json > study.json
python kivrenza.py investigate.kvz --verify study.json
```

The report includes pipeline.investigation and the retained input rows.
Keep exports private if your source data are sensitive. Verification
checks the inputs and calculations, not the causal assumptions.
