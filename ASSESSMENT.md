# Originality and competitive assessment

Private review, 16 December 2026. This targeted literature and product
review cannot establish worldwide novelty, legal clearance or adoption.

## Product decision

Focus on analysts who need another person to check a comparison. Lead
with a question, the smallest permitted change that reverses it, and
evidence a colleague can check independently. Keep Kivrenza as a private
codename. Avoid claims of being first, faster than all alternatives or
a replacement for general-purpose languages.

## Prior work that changes the design

| Source | Overlap | Design decision |
| --- | --- | --- |
| [Broderick, Giordano and Meager](https://arxiv.org/abs/2011.14999) | Studies how dropping observations can change conclusions and develops an approximation. | Cite this precedent. State the permitted changes and scope of every guarantee. |
| [R ballast, stress_fragility](https://cran.csiro.au/web/packages/ballast/refman/ballast.html) | Searches for subject removals that change mixed-model conclusions, including direction. Greedy and ranked methods give upper bounds. | Distinguish an exact minimum from a found example. Our strict mean comparison with a fixed reference solves a much narrower problem. |
| [Scorpion, Wu and Madden](https://www.vldb.org/pvldb/vol6/p553-wu.pdf) | Explains aggregate outliers using influential subsets of records. | Row attribution has precedent. Explain the difference between a hypothetical intervention and a causal explanation. |
| [ReproZip](https://www.reprozip.org/about.html) | Packages experiments for computational reproduction. | Emphasise the independent arithmetic checker. It verifies one specified claim without recreating an execution environment. |

## Language and ecosystem comparison

| Alternative | Existing capability | Implication |
| --- | --- | --- |
| [Python](https://docs.python.org/3/library/fractions.html) | Standard-library rational arithmetic. | Preserve the Python bridge. Compare verification effort with a well-written helper. |
| [R](https://www.stat.ethz.ch/R-manual/R-patched/RHOME/library/stats/html/influence.measures.html) | Regression deletion diagnostics. | Make the removal unit explicit when one subject contributes many rows. |
| [SQL / PostgreSQL](https://www.postgresql.org/docs/current/functions-aggregate.html) | Grouped calculations and numeric averages. | Use SQL as an independent reference, as in the SQLite example below. |
| [Julia](https://docs.julialang.org/en/v1/manual/complex-and-rational-numbers/) | Exact rational numbers. | Emphasise transparent assumptions and reproducibility. |
| [Rust](https://doc.rust-lang.org/std/primitive.i64.html) | Checked integer operations. | Consider native code only after measuring the benefit and testing exact parity. |
| [PRQL](https://prql-lang.org/book/reference/stdlib/transforms/aggregate.html) | Readable grouped pipelines. | Familiar syntax alone is weak differentiation. Test the extra challenge step. |
| [Malloy](https://docs.malloydata.dev/documentation/language/statement.html) | Reusable models and measures. | Carry population definitions consistently into exported evidence. |

These are documented overlaps. The review does not establish that any
tool lacks an equivalent workflow. Only the SQLite comparison below was
executed for this review. See [earlier performance tests](PRECISION.md)
for a different workload where specialised alternatives were faster.

## Reproduce one decision

Open Threshold or run `python kivrenza.py threshold.kvz`.

```text
from "threshold.csv"
ask mean of days by year
is 2026 below 2025?
challenge faster by removing up to 2 records
```

The reference has two observations of 10. The target has 4, 6 and 14.
Records are numbered after the header.

| Removed records | Target mean | Relative to 10 |
| --- | ---: | --- |
| None | 8 | Below |
| 3 | 10 | Tie |
| 4 | 9 | Below |
| 5 | 5 | Below |
| 3 and 4 | 14 | Above |
| 3 and 5 | 6 | Below |
| 4 and 5 | 4 | Below |

Run `python -m unittest test_threshold`. The [SQLite query](threshold.sql)
enumerates all seven permitted subsets using integer cross-products.
The [test](test_threshold.py) checks the unique reversing pair against
Kivrenza and its independent evidence verifier. It also tests a one-record
budget. The SQL reference is for small integer inputs and a budget of
two. It is a correctness check, not a speed benchmark.

**The reversal leaves only one target record.** A reviewer may reasonably
reject this scenario. The arithmetic does not justify deleting data.
This finding motivates the next feature.

## Name assessment

[kivrenza Processing Language](https://kivrenza.co/docs/apl/introduction)
already operates in analytics. [kivrenza computer algebra](https://github.com/daly/kivrenza)
has a separate software identity. The [kivrenza package on PyPI](https://pypi.org/project/kivrenza/)
belongs to another project. Our distribution uses `kivrenza-lang-prototype`
but the import and CLI still use `kivrenza`. Expect search and installation
confusion. Keep repository history intact. Screen names across language,
package and editor registries and relevant trademark registers before
launch. Plan CLI and import aliases before any migration.

## Proposed gates before 0.50

1. **0.46, minimum retained population.** Add a minimum survivor count
   to the search and verifier. Requiring two survivors in Threshold must
   allow the tie and exclude the reversal. Report the constraint explicitly.
2. **0.47, removal units.** Distinguish a row from an entity with repeated
   rows. Unequal entity sizes invalidate the existing row-based argument.
   Verify small cases exhaustively and label incomplete searches.
3. **0.48, evidence review.** Check whether a reviewer can identify the
   target, reference, assumptions, survivors and disclosure risks from the
   package. Test stale and altered files.
4. **0.49, usability and naming.** With owner approval, run a private
   comparison with a prepared Python or SQL helper. Alternate task order.
   Score correct interpretation, independent replay, errors and time.
   Record failures and review candidate names.
5. **0.50, specification.** Freeze only features with explicit semantics,
   editor agreement, portable checks and compatibility tests. Resolve
   the earlier telemetry warning before full regression testing.

No user trial, rename or public release has occurred.
