# Correcting measures in questions

Open Short in the playground and change `mean` to `avrage`.

```text
from "reversal.csv"
ask avrage of days by year
is 2026 below 2025?
challenge faster by removing up to 2 records
```

The interpreter stops before opening the CSV. It reports the physical
line number, including preceding blank lines and comments.

```text
Line 2 [AX101] unknown measure 'avrage'.
Did you mean: ask mean of days by year
Mean adds the values and divides by their count.
```

In VS Code, place the cursor on the underlined word and select Quick Fix
then Use mean. Only that token changes. Run again to check the entire
program. The interpreter never applies suggestions automatically.

| Code | Example | What to check |
| --- | --- | --- |
| AX101 | `avrage` | Check the spelling and intended statistic. |
| AX102 | `mean, mean` | Each measure should appear once. |
| AX103 | `mean,,max` | Remove an extra comma or supply a measure. |
| AX104 | `p101` | Use a lowercase p and a whole percentile from 0 to 100. |

Suggestions use a small set of familiar words and single spelling
edits. `medan` could mean either `mean` or `median`, so the editor
offers neither. A suggestion is also withheld if the proposed measure
is already in the list. Confirm that the statistic answers your question.
For example the mean of 2, 3 and 100 is 35 while the median is 3.

These diagnostics cover measure lists in a syntactically recognisable
`ask ... of ... by ...` line. The editor checks one measure issue at a
time. A valid statistic can still be unsuitable for a later step such
as a removal challenge, which requires mean alone.
