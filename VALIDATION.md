# Which records should the model never see during training?

Both examples use [960 synthetic renewals](renewals.csv) for 80 fictional
customers over 12 months. The generator reduces the chance of renewal
during November and December. No predictor describes that change.

## Test on unseen customers

Open New customers in the playground or run `python kivrenza.py groups.kvz`.

```kivrenza
take "renewals.csv"

learn renewed {
    using usage, spending
    compare models
    validate by customer_id
}

explain predictions
identify important features
test reliability
visualise performance
```

Kivrenza keeps all records for each customer together. It trains on 48
customers, selects the model using 16 others and tests on the remaining
16. This measures performance on unseen customers over the same period.

## Test on later periods

Open Later periods or run `python kivrenza.py later.kvz`.

```kivrenza
take "renewals.csv"

learn renewed {
    using usage, spending
    compare models
    validate over month
}

explain predictions
identify important features
test reliability
visualise performance
```

Training ends in July. August and September select the model. The final
three months are reserved for testing. Select December in the playground.

| Test month | Records | Predicted renewals | Observed renewals | Brier error |
| --- | ---: | ---: | ---: | ---: |
| October | 80 | 49.6% | 53.8% | 0.15166 |
| November | 80 | 46.2% | 27.5% | 0.20890 |
| December | 80 | 49.7% | 25.0% | 0.24615 |

The model increasingly overestimates renewals. The table alone cannot
determine why. Here the change was deliberately built into the generator.

## Allow time for outcomes to arrive

Add `gap 1 period` on a separate line after `validate over month`.
This removes July from training and September from validation. The
October to December test period is unchanged. Both gaps together exclude
160 records. Choose a gap based on when labels become available.

## Rules and limits

- Use one validation mode per program. Automatic validation from 0.27
  remains available for independent records.
- For by, Kivrenza trims outer whitespace, preserves case and leading zeros,
  then sorts unique keys by SHA-256 digest. Over sorts ISO dates in time
  order. Use YYYY-MM or YYYY-MM-DD consistently. Invalid or missing
  values stop execution.
- At least five distinct units are required. For N units, the first
  floor(3N/5) train the model. Validation extends to floor(4N/5).
  Remaining units form the test set. Equal keys or dates never split.
  Row proportions can vary with the number of records per unit.
- A gap counts distinct observed periods, even when calendar dates are
  missing. It removes units before both boundaries. After exclusions,
  at least 20 training rows, 5 validation rows and 5 test rows are
  required. Both outcomes must appear in training.
- The split key cannot be a predictor or target. Shared derivation
  inputs are rejected conservatively. The check cannot detect all
  aliases, proxy features, future information or preprocessing leakage.
- A date split can include the same customer on both sides. A group
  split can include dates in any order. Neither simultaneously tests
  unseen customers in a future period. Choose the question in advance.

## Verify the comparison

```sh
python kivrenza.py later.kvz --json > evaluation.json
python kivrenza.py later.kvz --verify evaluation.json
```

See pipeline.learning.validation for boundaries, excluded counts and
test-period metrics. Report exports include input rows, even those
excluded by the gap. Protect them like the original data.
