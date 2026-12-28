# From a question to a challenge

[Optional retention rule and version 2 evidence](RETENTION.md).

Start with the first three lines of [short.kvz](short.kvz). The synthetic
[CSV](reversal.csv) gives a mean of 9 days in 2026 and 10 days in 2025.
To ask how easily that conclusion could change, add the fourth line.

```text
from "reversal.csv"
ask mean of days by year
is 2026 below 2025?
challenge faster by removing up to 2 records
```

Run `python kivrenza.py short.kvz` or open Short in the playground.

The word `faster` names the claim. The first group is the target.
The second stays fixed. Kivrenza tests hypothetical removals in the target
and searches for the fewest that reverse the comparison. Here, excluding
record 3 leaves 9 and 12 days. Their mean is 10.5 days. The original
file is unchanged. This result measures sensitivity and provides no
reason to discard an observation.

## Inspect the assumptions

```sh
python kivrenza.py short.kvz --expand
python kivrenza.py short.kvz --inspect
python kivrenza.py short.kvz --evidence short-review.json
python kivrenza_verify.py short-review.json --csv reversal.csv
```

Expansion prints the [explicit program](reversal.kvz) without opening
the CSV. It preserves the parsed comparison, including the direction,
labels and budget. Source comments and layout are omitted. The two
programs have different source hashes and produce byte-identical
[evidence packages](EVIDENCE.md). Choose a new output name for each export.

## Boundaries

* Use one mean and a strict `below` or `above` comparison that holds
  initially. A tie does not qualify as a reversal. The target must retain
  at least one observation. Budget zero is allowed.
* Use a single identifier as the challenge name. Quote labels containing
  spaces or hash signs. Put the challenge directly after the comparison. An optional retention rule may follow.
* This short form does not combine with `within`, `explore` or `try`.
  Use the longer syntax for mixed changes or a standalone question
  when comparing several measures.
* The hypothetical removals are replayed on a copy. If the budget is
  insufficient the report describes an attempted path, with no minimum.
