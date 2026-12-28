# Writing a question in Kivrenza

[Language guide](GUIDE.md) | [Data adapters](DATA.md) | [Full grammar](SPEC.md)

Start with the question, then add a stress test only if you need one.
The following is a complete program. Run it with `python kivrenza.py ask.kvz`.

```kivrenza
from "appointments.csv"
ask mean, median, p90 of days by year
is 2026 below 2025?
try up to 10 more at 40
```

| Clause | What to write |
|---|---|
| from | Double-quoted CSV or Parquet path, relative to the program |
| ask | One or more distinct measures, then of COLUMN by GROUP |
| is | Two exact labels separated by below or above, ending with ? |
| explore | [Compare separate splits](EXPLORE.md) with mean included |
| within | Optional joint subgroup columns and minimum count per side. [See examples](WITHIN.md) |
| try | Optional count limit and the value of each added observation |

For a simple comparison, omit try. Unquoted labels are strings of ASCII letters,
digits and underscores. Quote labels containing spaces or punctuation. Labels
match exactly. Each clause occupies one line. Blank lines and full lines
beginning with # are ignored. Use one question per file. There is no AI
translation. Invalid wording produces a diagnostic rather than a guess.

## Reading the result

The example compares 2026 against 2025. All three answers start as yes.
Kivrenza tests each independently, adding 40-day waits only to 2026.
The p90 fails at one extra observation, mean at two and median at four.
Equality fails a strict claim. The original CSV never changes.

With --json, answers maps each measure to its two values and holds flag.
disagreement is true when those flags differ. With a trial, minimum is
zero for a comparison already false and null if there is no failure in
the budget. Positive results include previous, current and outcome.
Each trial has the same evidence digest as its equivalent breakpoint
program. See [claim semantics](SPEC.md) and [interoperability](INTEROP.md).

## Formal extension

```ebnf
question = "from" quoted NL
           "ask" statistic { "," statistic } "of" name "by" name NL
           "is" label ("below" | "above") label "?"
           [ NL (within | explore) ]
           [ NL "try" "up" "to" integer "more" "at" signed ]
```

The first version supports mean, median, p0 through p100, min, max and sum.
The same grouped counts serve all measures. For mixed types of edits,
use [challenge](CHALLENGE.md). Use [worlds](SPEC.md) for alternative inputs.
All previous program forms still work.
