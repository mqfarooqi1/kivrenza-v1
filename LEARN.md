# Can the model predict churn on unseen rows?

[Validate by group or over time](VALIDATION.md).

Choose Learn in the playground or run `python kivrenza.py learn.kvz`.
The [fictional CSV](churn.csv) contains 600 examples. The event generator
used tenure and spending in a logistic formula, with age as a noise feature.
The example favours logistic regression by design.

```kivrenza
take "churn.csv"

learn churn {
    using age, tenure, spending
    compare models
    validate automatically
}

explain predictions
identify important features
test reliability
visualise performance
```

## Model selection

The split uses the SHA-256 hash of the numeric feature vector, independent
of outcome and row order. Identical feature vectors stay together. Hash
buckets 0 to 59 train models, 60 to 79 select one and 80 to 99 evaluate
it. Actual proportions vary. Here the counts are 354, 127 and 119.

| Model | Validation Brier score |
| --- | ---: |
| Constant training event rate | 0.25934 |
| Single decision split | 0.19882 |
| Logistic regression | 0.16502 |

The Brier score averages squared differences between predicted probabilities
and binary outcomes. Lower is better. Ties favour the first model listed.
The decision split minimises training impurity, with at least five records
on each side and smoothed probabilities. Logistic regression uses training
means and standard deviations, 80 gradient steps and an L2 penalty of 0.01
on slopes. The winner is evaluated without fitting it again.

## What improved over the baseline?

Test Brier error was 0.12926 versus 0.23191 for the constant predictor.
At the 0.5 cutoff, 29 true positives and 68 true negatives gave 81.51%
accuracy. There were 8 false positives and 14 false negatives.

- Use **explain predictions** to select a test row. For logistic regression
  the intercept plus feature contributions gives log odds. The logistic
  function maps that sum to probability. Other models display their
  selected rule or the constant training rate.
- **identify important features** shuffles each feature five times with
  a fixed seed and reports the mean increase in test Brier error. Tenure
  had the largest increase. This measures model reliance. Correlated
  predictors can distort it. No causal inference follows.
- **test reliability** compares probabilities and outcomes within five
  equally wide probability bands, omitting empty bands. In the lowest
  band, mean predicted churn was 11.2% but observed churn was 2.4%.
  A model can classify many rows correctly and still misstate risk.
- **visualise performance** adds bars for accuracy and validation error.
  Leave optional lines in the order shown. A final reveal is optional.

## Before using another dataset

Supply a 0/1 target and 1 to 12 distinct numeric inputs. After splitting,
at least 20 training rows and 5 rows in each other split are required.
Training needs both outcome values. These are execution minimums only.
Missing numeric fields must be handled before learn. Training and evaluation
run on the retained rows. Save the final evaluation for a frozen analysis.

Kivrenza rejects the target as an input, direct derivation dependencies between
the target and a feature, and exact training-label copies or inversions.
It cannot identify every proxy, post-outcome field or preprocessing leak.
Use independent records. Repeated entities and dated records need a
different split. Changing the feature list can change the test rows.
Avoid tuning features against these test results. Use fresh evaluation data
after inspecting feature importance or changing the analysis.

## Check the result

In a UTF-8 shell run

```sh
python kivrenza.py learn.kvz --json > model.json
python kivrenza.py learn.kvz --verify model.json
```

The JSON includes retained rows, labels and model details. Protect it like
the source data. To score a new numeric mapping in Python, pass the
pipeline.learning.model object and a dictionary of feature values to
`kvz_learn.predict(model, values)`. Verification detects changes to
the saved result. It does not validate accuracy on a different population.
