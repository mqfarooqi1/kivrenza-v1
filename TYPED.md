# Check orders before calculating revenue

Run `python kivrenza.py typed.kvz` or choose Typed in the local playground.

```text
take "typed.csv"
expect {
    order_id is unique
    amount is money
    units is integer
    units between 1 and 100
    ordered is date
    contact is email
}
on violation {
    quarantine
    explain
    suggest repair
}
summarise by region {
    total = sum(amount)
}
reveal
```

| Source record | Outcome |
| --- | --- |
| 1 and 6 | Accepted. North totals 63/5, exactly 12.60. |
| 2 | Three decimal places, fractional units, impossible leap day and malformed email. |
| 3 and 4 | Both instances of 003 fail uniqueness. No winner is chosen. |
| 5 | Missing amount and units above 100. |

All rules see the original records. Eight failures exclude four records
once each. The result describes accepted orders only. Review rejected
orders before interpreting it as revenue for the whole business.

## Rule meanings

* `is money` accepts an optional sign, digits and optionally one or two
  digits after a decimal point. No currency conversion, symbols or rounding.
  Add `amount >= 0` to exclude refunds.
* `is integer` accepts digits with an optional sign. Use between for inclusive bounds.
* `is date` accepts real Gregorian dates written YYYY-MM-DD.
* `is email` checks a limited ASCII format with a dotted domain and an
  alphabetic suffix. It cannot confirm ownership or delivery.
* `is unique` compares exact strings including leading zeroes. Every rule
  requires a nonblank field. Typed formats reject surrounding whitespace.

These checks validate text without converting it. Use `on failure` or
`on violation`. Without explicit quarantine, any failed row stops the run.
`suggest repair` implies explain and gives one fixed review tip per reason.
It never edits data. Use `--json` for the rejected record numbers, rule
lines and suggestions under pipeline.contract. The audit omits raw failed
values. `--check` returns an error even when quarantine permits a report.

Eligible [grouped contracts stream](IMPACT.md). Buffered plans retain the 10,000-record limit.
