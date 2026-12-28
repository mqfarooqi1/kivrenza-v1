# How much of the comparison must remain?

Open Retain in the playground or run `python kivrenza.py retain.kvz`.

```text
from "threshold.csv"
ask mean of days by year
is 2026 below 2025?
challenge faster by removing up to 2 records
retain at least 2 records
```

The [sample](threshold.csv) compares 4, 6 and 14 days in 2026 with
10 and 10 days in 2025. The initial target mean is 8 days. The
reference mean stays fixed at 10. Try changing only the last line.

| Required target records | Permitted removals | Highest attainable target mean | Strict reversal |
| ---: | ---: | ---: | --- |
| 1 (default) | 2 | 14 | Yes, remove records 3 and 4 |
| 2 | 1 | 10 | No, removing record 3 gives a tie |
| 3 | 0 | 8 | No changes allowed |

A tie invalidates the original strict inequality but does not reverse
its direction. A null minimum means no strict reversal was possible
under the stated constraints. It does not establish statistical reliability.

## Rule semantics

* The floor applies only to the first group, for both above and below.
  It counts records, not distinct people. Pick it before reviewing results.
* The effective limit is the smaller of the removal budget and the
  target count minus the floor. A positive integer is required. A floor
  larger than the original target is rejected.
* The rule applies only to strict removal challenges. In the long form,
  put it after the budget inside the challenge block. Use
  `python kivrenza.py retain.kvz --expand` to see the equivalent program.
* Results show the requested minimum, permitted removals and actual
  number remaining in the hypothetical replay. The original file is unchanged.

## Independent replay

```sh
python kivrenza_verify.py retain.evidence.json --csv threshold.csv
```

The supplied package uses `kivrenza.strict-mean-removal/2`. The independent
checker tests only allowed survivor counts and compares the reported
remaining count with its reconstruction. Programs omitting the rule
still emit version 1. Older checkers need updating for version 2.
See [evidence](EVIDENCE.md) for disclosure and fingerprint limitations.

The SQLite comparison checks all permitted subsets of the sample.
The exhaustive test also covers 540 non-tied four-record sequences,
four floors and three budgets. Both implementations matched the exact
minimum across all 6,480 combinations.
