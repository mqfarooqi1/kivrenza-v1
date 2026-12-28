# Calculate and explain growth

Run the [example](growth.kvz) with Python 3.10+.

    python kivrenza.py growth.kvz

~~~text
define growth from previous to current
    require previous != 0
    return (current - previous) / previous * 100

sales = [120, 145, 180]

show growth from 120 to 180
explain result
show growth across sales
~~~

Sales rose by 60 from a starting value of 120. The formula multiplies
60 / 120 by 100, giving 50 percent. The middle value matters when you
ask for consecutive changes. The first interval gives 125/6 percent
(about 20.83%) and the second gives 700/29 percent (about 24.14%).
Adding interval percentages does not give the overall growth rate.

## Function rules

The two names after from and to are positional parameters. A final return
closes the definition. Indentation is for readability. Zero or more require
lines may precede the return. With a zero baseline this example stops and
identifies the failing pair. Use a positive baseline requirement instead
if negative sales are outside your model.

Both growth(120, 180) and the show statement call the same function. Use
ordinary calls inside expressions. A series is a named sequence of at least
two numeric expressions. Across evaluates adjacent pairs in order. It does
not sort them. Series currently work at the top level with show across.

Place explain result immediately after show. It records the outer function,
formula, input means and standard deviations, passed requirements and return
line. The JSON output includes those inputs, which may be sensitive.
[Nested calls](CHANGES.md) in the function body include their inputs and returned estimates.

## Running locally

Use kivrenza, kivrenza-play and kivrenza-verify after installation.
The playground accepts only bundled modules.
