# Which orders contributed to each country’s profit?

Select **Connect** in the playground or run `python kivrenza.py orders.kvz`.
The fictional [orders](orders.csv) and [customers](customers.csv) files
share a customer_id column. One customer can place several orders.
Each order needs exactly one matching customer.

```kivrenza
take "orders.csv"
connect "customers.csv" by customer_id
expect many to one

derive profit = revenue - cost
summarise by country {
    total = sum(profit)
}
rank total descending
reveal
```

| Country | Profit | Order rows | Customer rows |
| --- | ---: | --- | --- |
| Australia | 180 | 1, 3, 4 | 2, 2, 3 |
| Canada | 150 | 2 | 1 |

Read the two row lists in parallel. Customer row 2 occurs twice because
orders 1 and 3 belong to the same customer. Those orders contributed 40
and 90. Order 4 added 50. The two countries account for all 330 profit.
Customer row 4 has no orders. It appears in the unused count.

## What the check guarantees

- Place one connect immediately after take. Follow it with expect many to
  one before filtering or calculating. The check covers all input records.
- A single shared column identifies the match. Keys compare as exact CSV
  text. Leading zeros, spaces and case matter. A blank or whitespace-only
  key on either side stops execution.
- Duplicate keys anywhere in the second file, unmatched orders and
  overlapping non-key column names stop execution before totals are
  computed. Unused unique customers are allowed and reported.
- Both files must meet the pipeline CSV rules, including the 10,000-row
  limit per file. Use the command line for two custom files in the same
  directory as the program. The playground supports the bundled pair or
  one uploaded source file with a bundled lookup.
- Match counts describe the inputs before later filters. Output row
  numbers trace only the retained records. Row 1 follows the CSV header.

## Try a failure safely

In a copy of the example folder, append a second 001 customer to
customers.csv. Run the program again. The duplicate diagnostic identifies
both customer rows and no total is produced. Restore the original file
and change 001 to 1. Two orders now have no match.

## Verify both inputs

In a UTF-8 shell run

```sh
python kivrenza.py orders.kvz --json > orders.json
python kivrenza.py orders.kvz --verify orders.json
```

The JSON stores the lookup hash and unused row numbers under
`pipeline.connection`. Changes to either CSV invalidate verification,
including edits to customers with no orders.
