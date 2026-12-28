# Kivrenza language specification · 0.4

This is the historical 0.4 specification. The current [0.90 candidate syntax](SYNTAX_CANDIDATE.md)
includes these forms and links to the later language extensions.

[Stream grouped CSV summaries and use reveal totals](SCALING.md).

[Profile retained rows and inspect diagnostic evidence](PROFILE.md).

[Validate by group or over time](VALIDATION.md).

[Train and evaluate a binary classifier](LEARN.md).

[Compare monthly forecasting models](FORECAST.md).

[Compare exposure groups and test sensitivity](INVESTIGATE.md).

[Set a probability requirement for a goal](RISK.md).

[Find a feasible target with achieve](GOALS.md).

[Change assumptions with simulate and compare the results](SIMULATE.md).

[Check input data with expect and quarantine](CONTRACTS.md).

[Formatting, input checks and shared syntax rules](TOOLING.md)

[Chart a grouped measure and inspect its evidence](CHARTS.md) in the Chart example.

[Explain a ranking and test first place](RANKING.md) in the Stability example.

[Connect two CSV files with a checked relationship](CONNECT.md) in the Connect example.

[Work with dates, text and missing values](VALUES.md) in the Tickets example.

[Build a table pipeline](PIPELINES.md) in the Sales example.

[Calculate and test each CSV row](ROWS.md) in the Rows example.

[Write functions and test decisions](FUNCTIONS.md) with the Functions example in the playground.

[0.12 exploratory comparisons](EXPLORE.md)

[0.11 subgroup comparisons](WITHIN.md)

[0.10 question syntax](ASK.md) | [Language guide](GUIDE.md)

**0.7 extension** | [Standardisation and population mix sensitivity](EFFECT.md)

**0.6 extension** · [Challenge a mean comparison](CHALLENGE.md)

**Status** Experimental. This document defines the portable syntax and behaviour
of the 0.4 interpreter. [Start with the short guide](SYNTAX.md) or run
`python -m unittest -v test_spec` to check the examples below.

An Kivrenza program asks one of three questions. Each fenced Kivrenza example
is a complete file. Save it beside the interpreter and run
`python kivrenza.py example.kvz --json`.

| Question | Program form | Result |
|---|---|---|
| How many extra observations break a claim? | [CSV](#1-csv-claims) | First failure or a bound |
| How likely is a comparison? | [Model](#2-uncertainty-models) | Means, standard deviations and probabilities |
| What changes when assumptions change? | [Worlds](#3-worlds) | Outputs and changes from baseline |

## Source and notation

Use UTF-8 with an optional initial BOM. The conventional suffix is `.kvz`.
Keywords and names are case-sensitive. Use ASCII letters or an underscore
first, then letters, digits or underscores. For portability avoid Python
keywords in names because 0.4 uses Python's expression parser. Additional
spellings accepted by that parser are outside this portable grammar.

Quoted grammar terminals are literal. Brackets mark optional parts, braces
indicate repetition, and a vertical bar separates alternatives. A program
must consume the whole file. Whitespace separates words. In models and
worlds, put each declaration, block header and closing brace on its own
line. Blank lines and text from # to the end of a line are ignored in
these two forms. Indentation is cosmetic. Use four spaces inside blocks.

```ebnf
program    = csv | model | scenarios
digit      = "0" | "1" | "2" | "3" | "4" | "5" | "6" | "7" | "8" | "9"
integer    = digit { digit }
number     = integer [ "." integer ]
signed     = [ "+" | "-" ] number
relation   = "<" | ">"
```

Use ordinary decimal notation without exponent or thousands separators.
Avoid leading zeroes in model integers. A comparison is strict. Equality
makes either comparison false.

## 1. CSV claims

```kivrenza
use "appointments.csv"
group by year
claim faster {
    mean(days["2026"]) < mean(days["2025"])
}
breakpoint faster {
    add up to 10 records at 40
}
```

```ebnf
csv       = "use" quoted "group" "by" name
            "claim" name "{" aggregate relation aggregate "}"
            "breakpoint" name "{" "add" "up" "to" integer "records" "at" signed "}"
aggregate = statistic "(" name "[" quoted "]" ")"
statistic = "mean" | "sum" | "min" | "max" | "median" | percentile
```

Here `quoted` is a nonempty double-quoted path or group label with no
embedded double quote or newline. Backslashes are literal. A percentile
is p followed by one or two digits, or p100. CSV statements allow line
breaks between words but no comments. Repeat the exact claim name,
statistic and numeric column. Use different labels and different grouping
and numeric columns.

Read a UTF-8 comma-separated file relative to the program unless the
path is absolute. Headers must be unique. Rows must match the header
width and have a nonblank group. Match labels as exact strings. Both
selected groups must contain observations. For selected rows trim the
numeric field and require a signed decimal. Do not impute missing data.
Only run trusted programs because the path can select local files.

For each integer k from zero through the inclusive limit, conceptually
append k copies of the specified value to the left group only. Return the
smallest k making the comparison false. The input file stays unchanged.
For percentile q, sort n values ascending and interpolate linearly at
zero-based rank (n - 1)q/100. Median is p50. A first failure may be
temporary. These calculations measure sensitivity to one specified change.

In the example, the left mean moves from 10 to 16 to 20. The right mean
stays at 20. Two rows break the claim by equality.

## 2. Uncertainty models

```kivrenza
offset : uncertain = 0 ± 2
before : uncertain = 20 +/- 3
after : uncertain = 15 +/- 4
saved : estimate = (before + offset) - (after + offset)
improved : probability = saved > 0
```

```ebnf
model       = declaration { declaration }
declaration = input | probability
input       = name ":" "uncertain" "=" constant ( "±" | "+/-" ) constant
            | estimate
estimate    = name ":" "estimate" "=" expression
probability = name ":" "probability" "=" expression relation expression
expression  = product { ( "+" | "-" ) product }
product     = unary { ( "*" | "/" ) unary }
unary       = ( "+" | "-" ) unary | number | name | "(" expression ")"
```

A constant is an expression without names. Bind each name once. Resolve
references to earlier numeric declarations only. Unary signs bind first,
then products and divisions, then sums and differences. Binary operators
at the same level associate left to right.

| Type | Rule |
|---|---|
| uncertain | Independent normal source with given mean and nonnegative standard deviation. Zero deviation is deterministic. |
| estimate | Linear expression retaining the identity of every contributing source. |
| probability | Final numeric output in [0, 1]. Cannot appear in another expression. |

Represent each numeric value as m + sum(a_i Z_i), where the Z_i are
independent standard normal sources. Addition and subtraction combine
matching coefficients. Multiplication needs at least one deterministic
operand. Division needs a nonzero deterministic divisor. Means and
coefficients use rational arithmetic. Standard deviation is the square
root of the sum of squared coefficients.

For a greater-than comparison subtract right from left. For less-than
reverse the subtraction. With difference mean m and deviation s greater
than zero, return the standard normal cumulative probability at m/s.
When s is zero, return 1 if m is positive and 0 otherwise. Floating-point
tails can round to zero or one. The model describes supplied assumptions,
without fitting a distribution to data.

The same offset cancels in the example. Saved days have mean 5 and
standard deviation 5. The probability is approximately 0.841344746.

## 3. Worlds

```kivrenza
world baseline {
    demand : uncertain = 100 +/- 10
    capacity : estimate = 110
}
world expanded extends baseline {
    capacity : estimate = 120
}
compare {
    spare : estimate = capacity - demand
    covered : probability = spare > 0
}
```

```ebnf
scenarios = "world" name "{" input { input } "}" child { child }
            "compare" "{" output { output } "}"
child     = "world" name "extends" name "{" { input } "}"
output    = estimate | probability
```

World names are unique. The first world defines the baseline. Each child
copies an earlier parent's declarations and may replace an input once,
keeping its type and original position. Re-evaluate the resulting inputs
in baseline order. Siblings do not affect each other. Output names must
be unique and separate from input names. The final block runs once per
world in that world's environment. Parallel evaluation preserves source
order. Always compare against the first world, including for grandchildren.

Here mean spare capacity rises from 10 to 20. The probability rises from
84.13% to 97.72%, a change of about 13.59 percentage points.

## 4. Results and failures

`python kivrenza.py FILE --json` writes one JSON object. The Python entry
point `kivrenza.run(path, workers=1)` returns its dictionary equivalent.
Each report includes program_sha256 over the original source bytes.

| Form | Fields and interpretation |
|---|---|
| CSV | csv_sha256, counts, values and means by group. minimum is 0 for initial failure, null if no failure within the bound, otherwise the first failing count. For positive counts previous and current give the boundary values and outcome is tie or reversal. |
| Model | results maps names to type and either mean and sd, or value for probability. |
| Worlds | baseline, parents and worlds. Each output adds delta_mean or delta_pp relative to baseline. |

Exact means, statistic values and mean changes are decimal integer or
fraction strings. Standard deviations, probabilities and percentage-point
changes are floating-point numbers. Use --workers 1 for sequential worlds.
The default uses up to four processes.

Invalid syntax, unresolved references, incompatible types, invalid input
data and missing files stop the program. The CLI reports a diagnostic on
stderr and exits with status 2 for these input errors. Diagnostic wording
is implementation-specific. World expression errors refer to the expanded
world's declaration order. There are no user-defined functions, loops,
imports or implicit conversions between the three program forms.
