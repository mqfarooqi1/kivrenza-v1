# Which regions disappeared after validation?

Run `python kivrenza.py impact.kvz` or open Impact in the playground.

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
    show impact
}
summarise by region {
    total = sum(amount)
}
reveal totals
```

| Region | Accepted | Rejected | Reported total |
| --- | ---: | ---: | --- |
| North | 2 | 1 | 63/5 (12.60) |
| West | 0 | 2 | No accepted records |
| South | 0 | 1 | No accepted records |

Only North remains. This result cannot establish which region earned
the most across all orders. Rejected records may have invalid amounts or
duplicate IDs. Kivrenza reports coverage without estimating their value.

`show impact` exposes original group labels, including rejected groups.
Use a non-sensitive grouping column. JSON stores counts under
`pipeline.contract.impact` in first-seen input order. Each record counts
once even if several rules fail. Use this action with a streaming summary
directly after the contract. Filters and derived fields would make the
comparison ambiguous. Use `quarantine` explicitly to continue after failures.

## Execution

`python kivrenza.py impact.kvz --plan` previews two passes. A unique rule
counts each exact key before validating, so even the first occurrence of
a repeated key is rejected. The engine checks the two CSV hashes before
returning a report. Keep the source file stable. Without uniqueness,
eligible plans validate and aggregate in a single pass.

See [streaming calculations](SCALING.md) for supported measures.
Ordinary streaming contracts allow keep and derive after validation.
Buffered operations such as median still have a 10,000-record limit.
The playground retains its upload limit. Use local files for large runs.

## Local measurements

Run `python benchmark_validation.py`. Ten synthetic groups share one
decimal value per record. The first and last identifiers match. Timings
are single wall-clock observations with a separate tracemalloc run for
peak Python allocations. Other checks were running on the machine.

| Records | Strategy | Seconds | Peak MiB |
| ---: | --- | ---: | ---: |
| 10,000 | Buffered with uniqueness and references | 0.236 | 5.493 |
| 10,000 | Streaming with uniqueness and references | 0.339 | 1.302 |
| 100,000 | Streaming with uniqueness and counts | 2.976 | 9.602 |
| 100,000 | Streaming with money check only and counts | 2.605 | 0.300 |

The two 10,000-record reports matched. The two-pass run traded time
for lower peak allocations. At 100,000 records, uniqueness excluded both
duplicates. The money-only run retained every record. In 0.34, [temporary SQLite storage](INDEXING.md) can take over when the key index grows. The 0.33 key counts grew with
distinct identifiers. Detailed failures, group labels and optional source
references also consume memory. These figures exclude process overhead.
