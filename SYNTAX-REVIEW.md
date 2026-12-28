# How to start an Kivrenza program

Choose the question you want answered. These three examples all work
with the same synthetic [waiting times](reversal.csv).

## Is the average lower?

```text
from "reversal.csv"
ask mean of days by year
is 2026 below 2025?
```

Start with `from` for a direct question. Here the answer is yes. The
means are 9 and 10 days. This alone says nothing about the robustness
of the comparison.

## Which observation could change the answer?

```text
use "reversal.csv"
group by year
claim faster {
    mean(days["2026"]) < mean(days["2025"])
}
challenge faster {
    allow removal
    budget 2 records
}
show first reversal
replay reversal
```

Start with `use` for a named claim or standardised effect. The third
record is enough to reverse this comparison in a hypothetical replay.
See [evidence export](EVIDENCE.md) for independent verification.

## What goes in the report?

```text
take "reversal.csv"
summarise by year {
    average = mean(days)
}
rank average ascending
reveal totals
```

Start with `take` to build a table. This produces two rows, including
the count behind each mean. Use `reveal` instead of `reveal totals`
when you need original record numbers.

## Inspect before running

```sh
python kivrenza.py reversal.kvz --inspect
```

The JSON identifies a reversal on year and days using mean. The
evidence flag indicates a compatible syntax. It cannot tell you whether
the input exists or whether the claim holds. The command reads only
the program. It skips imports, CSV access and evaluation. It reports
nonblank code lines, the first statement line and maximum brace depth.

Use `--plan` for CSV execution strategy, `--check` to run against real
inputs and `--verify` to compare a saved report. Inspection does not
replace any of these checks.

## Architecture review for 0.41

The gallery contains 21 pipelines, three questions, three models, three
breakpoints, one mixed challenge, one strict reversal, one standardised
effect and one worlds program. The shared entry point in kvz_frontend.py
routes these forms. kvz_source.py handles quote-aware scanning. The
claim parser exposes named fields. The interpreter, evidence exporter
and data adapters use the same recognition rules. Leading byte order
marks and inline comments now work consistently for adapter column
discovery. A quoted hash remains part of the text.

| Finding | Decision |
| --- | --- |
| Similar tasks begin with three different verbs | Keep existing programs valid. Teach the choice with one dataset and test comprehension before changing grammar. |
| A tie defeats a strict claim but does not reverse its direction | Preserve both meanings and show them separately in future diagnostics. |
| The model language includes declarations, imports and functions. Worlds start with world. | Retain both forms until a shared expression grammar is tested against existing examples. |
| Blocks and model declarations have distinct parsers | Inspection checks structure and routing. Deeper semantic checks still belong to execution. |
| The editor maintains separate JavaScript rules | Add shared positive and negative fixtures before introducing new syntax. |

### 0.42 compatibility check

[The short form](SHORT.md) now connects a question to a strict reversal.
The question, claim and table tests compare the same group identifiers and means.
The explicit syntax remains available. Shared editor and interpreter fixtures
cover direction, quoted labels, budgets and statement order.
