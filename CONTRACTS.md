# Which records can enter the analysis?

Run `python kivrenza.py quality.kvz` or open **Quality** in the local
playground. The [example CSV](quality.csv) contains seven fictional records.

```kivrenza
take "quality.csv"

expect {
    customer_id unique
    age between 0 and 120
    email present
    income >= 0
}

on failure {
    explain
    quarantine
}

reveal
```

Only rows 1, 6 and 7 reach reveal. Four rows fail seven checks.

| Source row | Reason |
| --- | --- |
| 2 | Shares its customer ID with row 3 |
| 3 | Duplicate ID, age above 120, blank email and negative income |
| 4 | Email contains only whitespace |
| 5 | Age is text where a number is required |

The income sum of accepted records is 95,000. Edit the income rule to
`income > 0` and run again. Row 6 now fails too. The accepted row count
changes, but the sum stays the same. Review both counts and totals.

## Contract rules

Use one expect block directly after take, or after connect and its
mandatory expect many to one statement. Joins validate first. Use one rule
per line. All rules see the same input rows, before filters or calculations.

- **present** requires a nonblank value. It does not check email syntax.
- **unique** requires a nonblank key. Every occurrence of a duplicate
  fails. Exact text determines equality, so 001 differs from 1.
- **between** includes both endpoints. The lower bound must come first.
- **Numeric comparisons** support >=, <=, >, <, == and != against a
  decimal constant. Missing and nonnumeric values fail the rule.

Empty and whitespace-only fields count as missing. NA is literal text.
A misspelled column, malformed CSV or invalid rule stops execution.

## Failure handling

Without quarantine, any failed record stops the run. An optional
on failure block can request explain, quarantine or both. With quarantine,
explain lists failed rules in the console and playground. With explain
alone the run stops with a diagnostic. Quarantine excludes invalid rows
from subsequent calculations in memory. The CSV is never rewritten.

Under pipeline.contract the JSON report stores rule counts and rejected
row numbers mapped to rule lines and reasons. It does not store copies of
the rejected values. Inspect the original file using the row numbers,
starting at 1 after the header. Accepted data can still appear in exports.

## Checking and reproducing results

`python kivrenza.py quality.kvz --check` deliberately returns a nonzero
exit code for this example because records were quarantined. Use it when
a downstream process requires every record to pass.

In a UTF-8 shell run

```sh
python kivrenza.py quality.kvz --json > quality.json
python kivrenza.py quality.kvz --verify quality.json
```

Verification checks reproducibility, including the original CSV bytes.
An unchanged report can verify successfully even when some rows failed
the contract. Changing any rejected record invalidates verification.
