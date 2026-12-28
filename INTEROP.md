# One summary from Python, R and SQL

For exact evidence exports and independent audits across Python, R, CLI and playground, see the [portable-evidence interface](PORTABLE_EVIDENCE.md).

Run the examples from the repository root. The same [program](exchange.kvz)
works with the supplied [CSV](exchange.csv) and an ordered table.

```text
take "exchange.csv"
keep amount is present
summarise by account {
    total = sum(amount)
    average = mean(amount)
}
rank total descending
reveal totals
```

`python kivrenza.py exchange.kvz --table` emits UTF-8 CSV.

| account | total | average | source_count |
| --- | ---: | ---: | ---: |
| 001 | 3/10 | 3/20 | 2 |
| NA | 3/10 | 3/10 | 1 |
| 1 | -1/20 | -1/20 | 1 |

The first two groups tie. Account 001 came first and has two amounts.
The literal account NA has one present amount. The explicit keep step
excludes the blank before taking the mean. Without it, blank numeric
cells fail validation. Import every output field as text to avoid a
spreadsheet interpreting fractions as dates or stripping leading zeroes.

## Python

```python
from pathlib import Path
from decimal import Decimal
from fractions import Fraction
from kivrenza import run_table, table_rows

program = Path("exchange.kvz").read_text(encoding="utf-8")
rows = [("001", Decimal("0.10")), ("NA", "0.30"), ("001", "0.20"),
        ("NA", None), ("1", "-0.05")]
report = run_table(program, ["account", "amount"], rows)
header, *values = table_rows(report)
assert Fraction(values[0][2]) == Fraction(3, 20)
```

For a data frame with compatible types, pass `frame.columns` and
`frame.itertuples(index=False, name=None)`. Convert missing values to
None first. Binary floats are rejected. Supply original decimal text
when available. Converting an already rounded float cannot recover lost digits.

## SQL via Python

Continue the Python example. The application controls the query and connection.

```python
import sqlite3
from kivrenza import run_cursor

with sqlite3.connect(":memory:") as db:
    db.execute("create table ledger(account text, amount text)")
    db.executemany("insert into ledger values (?, ?)",
                   [(a, None if x is None else str(x)) for a, x in rows])
    cursor = db.execute("select account, amount from ledger order by rowid")
    assert list(table_rows(run_cursor(program, cursor))) == [header, *values]
db.close()
```

Use a unique ordering key for reproducible ties and record references.
The adapter consumes the remaining rows of an iterable DB-API cursor.
It leaves transaction and connection management to the caller.
SQLite was tested. Kivrenza performs grouping locally. SQL pushdown and
other drivers are outside this comparison.

## Base R

```r
source("kivrenza.R")
d <- data.frame(account = c("001", "NA", "001", "NA", "1"),
                amount = c("0.10", "0.30", "0.20", NA_character_, "-0.05"))
result <- kivrenza_table("exchange.kvz", d)
stopifnot(identical(result, kivrenza_table("exchange.kvz")))
```

Use integer or character columns. Put take first when binding a data frame.
The resulting data frame has character columns, even when empty.

## Scope and verification

Use [single-source streaming summaries](SCALING.md) for portable programs.
The adapters stage a temporary UTF-8 CSV on disk and clean it up on exit.
SQL NULL, Python None and R missing values become blank cells. Empty strings
and missing values cannot be distinguished after staging. File hashes
describe the actual bytes and may vary by writer. Compare table values
across writers. Retain JSON reports for audit and verification.

`reveal` includes source_rows and `reveal totals` includes source_count.
If a name collides, the evidence column gains leading underscores.
The table export omits stages, lookup references and charts.

Run `python -m unittest test_tables` and `Rscript --vanilla test_bridge.R`.
Both use integer cents for independent arithmetic checks. The sample
covers ties, blanks, negative amounts and identifiers that resemble numbers.
