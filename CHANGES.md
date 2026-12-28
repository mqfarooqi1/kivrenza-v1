# Did growth speed up?

Run `python kivrenza.py changes.kvz` or choose **Changes** in the
playground. The [example](changes.kvz) uses four sales measurements.

~~~text
define difference from old to new
    return new - old

define growth from previous to current
    require previous != 0
    return difference(previous, current) / previous * 100

sales = [100, 120, 132, 165]
rates = growth across sales
explain result

shifts = difference across rates
show shifts
~~~

| Sales interval | Increase | Growth | Change from prior rate |
|---|---:|---:|---:|
| 100 to 120 | 20 | 20% | No prior rate |
| 120 to 132 | 12 | 10% | -10 percentage points |
| 132 to 165 | 33 | 25% | +15 percentage points |

Growth slowed once and then accelerated. The second interval shows how
the explanation works. The inner function returns 12, then growth divides
12 by 120 and multiplies by 100. The outer result is 10 percent.

## Reuse a calculation

`rates = growth across sales` saves one result per adjacent pair in input
order. An input of length N produces N minus one results. A single result
can be displayed but cannot feed another pairwise operation. Use `show rates`
to print a saved series. Positions in the output start at one. Values keep
their exact arithmetic and shared uncertainty until display.

## Read an explanation

Place `explain result` directly after a transformation to display each
result and its calculation while saving the series. Without that line,
assignment alone prints nothing. With `--json`, inspect each output's
`explanation.calls` in evaluation order. Leaf calls omit the calls field.
Each nested entry includes the source, return line, inputs, guards that
passed, formula and returned estimate. The evaluator records actual calls
without running them twice. It does not trace earlier assignments or the
input expressions evaluated before entering the displayed function.

Keep explanations private when inputs are sensitive. A failed guard
stops the calculation and identifies the pair. No partial series is saved.
