# Where did these numbers come from?

Run `python kivrenza.py history.kvz` or select History in the playground.

~~~text
define difference from old to new
    return new - old

define growth from previous to current
    require previous != 0
    return difference(previous, current) / previous * 100

sales = [100, 120, 132, 165]
rates = growth across sales

shifts = difference across rates
show shifts
explain origin
trace dependencies
~~~

The first shift is -10 percentage points. The original sales values 100,
120 and 132 produce growth rates of 20% and 10%. Subtracting the first
rate from the second gives -10. The second shift uses 120, 132 and 165,
yielding +15 percentage points. The two windows overlap.

Use either instruction or both directly after showing a saved series.

* `explain origin` includes the source series, its line, the original
  expressions, their measured values and the window width. For output
  position i, take that many consecutive inputs starting at i. Positions
  begin at one. Treat those inputs as sensitive.
* `trace dependencies` lists each series once in calculation order with
  its line and count. Transformations include the source module, return
  formula and parent series. This option alone omits the input list.
  Formulas and final output values can still be sensitive.

Reports use one history entry per requested series and do not rerun
calculations. The trace ends at the original series expression. Use
`explain result` for nested calls inside a transformation.

## Select one result

In 0.54, use `show shifts at 2` followed by `explain origin` to display
only the second shift and only its three original sales inputs (positions
2 through 4). `trace dependencies` may also follow. The JSON history is
keyed by `shifts[2]` and the origin includes one-based `position`, `start`
and `end`, with the same width as the full-history report. Existing
`show shifts` and its report shape remain unchanged.

This is selective disclosure, not anonymisation: declared scalar results,
other output statements, formulas and selected values may still be sensitive.
Indices must be positive integers within the displayed series. The same
program still evaluates every transformation and its requirements.

Run `python kivrenza.py history_window.kvz --json`.

## Trace expressions

Version 0.55 can inspect the first source series behind a displayed result:

~~~text
base : uncertain = 100 +/- 2
let multiplier = 2
let adjusted = base * multiplier
sales = [987654, adjusted + 10, adjusted + 20, 876543]
show sales at 2
trace expressions
~~~

`trace expressions` adds an `expressions` object to the selected history entry.
It can be combined with `explain origin` and `trace dependencies`. It lists:

* `inputs` — the source expressions in the selected contiguous window, with
  one-based position, exact mean, standard deviation, direct scalar names,
  direct function calls and exact signed noise coefficients.
* `scalars` — the transitive closure of referenced scalar declarations in
  declaration order, with their source lines, formulas, results and coefficients.
* `functions` — functions called directly or indirectly by these source
  expressions, with module, return line, formula, parameters and requirements.
* `output_coefficients` — exact signed noise coefficients of the displayed
  outputs, including cancellations across the transformation chain.

The coefficients multiply independent standard-normal sources. In
`expression_history.kvz`, two source expressions have coefficient `base=4`.
They share the same source uncertainty. Subtracting them produces exactly 10
with an empty coefficient map: that shared uncertainty cancels. This follows
from the declared model, not evidence that a real-world measurement is certain.

The closure is syntactic, not a causal or numerical attribution: a variable
can be referenced even when its coefficient cancels or its value is multiplied
by zero. Nested transformation functions are covered by `explain result` and
series-level `trace dependencies`, not this source-expression closure. The
trace reads already computed values; no expressions or functions run again.

The entire model is still evaluated and the usual scalar results remain in
the report. Treat selected formulas, values and coefficients as sensitive;
this is not a redaction or anonymisation mechanism.

Run `python kivrenza.py expression_history.kvz --json`, or choose
**Expression provenance** in the playground.

## Portable evidence

Use [independent provenance verification](PROVENANCE.md) to export selected
exact expression claims and verify them from the original program and modules.

## Migration notes

Use `kivrenza.py`, `kivrenza_verify.py`, `kivrenza_play` and
`.kvz` examples. Reinstall the project and VS Code extension after
switching from an earlier checkout. Recreate SQLite aggregates with
`kivrenza_claim`. The package namespaces and report fingerprints changed.
Use the checker from the original commit for pre-migration evidence.
Keep the original evidence intact when comparing versions.
