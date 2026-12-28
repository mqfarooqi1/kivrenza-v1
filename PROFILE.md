# What should I check before modelling?

Choose Profile in the playground or run `python kivrenza.py profile.kvz`.
The [fictional activity table](activity.csv) has twelve records and five
columns. It illustrates how a nearly complete dataset can still be misleading.

```kivrenza
take "activity.csv"

understand data {
    discover structure
    detect missing
    identify duplicates
    discover relationships
    detect anomalies
    assess quality
}

explain findings
suggest improvements
visualise profile
```

## Inspect the findings

| Check | Finding | What to do |
| --- | --- | --- |
| Completeness | 59 of 60 cells have values | Inspect channel on row 5. |
| Calendar | May 2025 is absent | Confirm that monthly reporting was expected. |
| Duplicates | Row 12 repeats row 3 | Check whether these represent separate events. |
| Outliers | Row 11 has 1000 visits and one order | Check units and the source record. |
| Relationship | Visits and orders have a correlation of -0.343 | Compare with the sensitivity calculation. |

With row 11 omitted from the comparison, the correlation becomes +1.000.
The other rows were designed to fall on a straight line. The sign change
shows that the result depends on one record. It does not establish that
the record is wrong. No data are removed or corrected by the profiler.

## Language and methods

Use one or more distinct checks inside understand data. Put the block
after input preparation and before aggregation. The profile ends the
pipeline. The optional lines explain findings, suggest improvements,
visualise profile and reveal follow in that order.

- **Structure.** Each field has a preliminary type and a distinct nonblank
  count. The structure check adds numeric extrema and median or calendar
  gaps between the first and last ISO month or date. All calendar days
  count, including weekends. Names ending in _id, id itself and columns
  with zero-padded integers are treated as likely identifiers. This
  heuristic can exclude a numeric measurement. Mixed fields are reported
  separately rather than coerced.
- **Missing values.** Only empty or whitespace-only cells count as missing.
  Literal NA and zero count as present. Completeness is the fraction of
  populated cells, not a judgement about correctness.
- **Duplicates.** Full-row duplicates compare all retained columns in
  their current form. The first occurrence is the reference. All nonblank
  occurrences of a repeated identifier are counted separately.
- **Anomalies.** At least eight numeric values are required. Quartiles
  are the medians of the lower and upper halves, excluding the centre
  observation for odd sizes. Flags lie strictly beyond 1.5 interquartile
  ranges from the quartiles. When the interquartile range is zero, any
  differing value outside the quartiles is flagged.
- **Relationships.** Up to twelve numeric fields are compared pairwise.
  Each Pearson correlation needs at least four complete pairs and
  nonzero variation in both fields. Combining this check with anomaly
  detection repeats the calculation without pairs flagged in either
  column. Unavailable estimates remain unavailable. Correlation does
  not establish causation. Omit discover relationships for wider data.

## Trace and verify

Samples list up to ten source row numbers per finding. Numbers start at
one after the CSV header and remain stable through filters. Profile JSON
omits the raw row table but still includes column names, statistics,
source references and any earlier contract or join audit. It may be sensitive.

In a UTF-8 shell run

```sh
python kivrenza.py profile.kvz --json > profile.json
python kivrenza.py profile.kvz --verify profile.json
```

Use [contracts](CONTRACTS.md) in a separate analysis when you decide
which checks must block processing. Profiling alone never quarantines data.
