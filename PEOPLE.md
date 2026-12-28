# How many people would change the conclusion?

Run the synthetic [example](people.kvz) from the repository root.

```sh
python kivrenza.py people.kvz
python kivrenza_verify.py people.evidence.json
```

```kivrenza
from "visits.csv"
ask mean of days by year
is 2026 below 2025?
challenge faster by removing up to 2 people
identify people by patient_id
retain at least 2 people
```

The [six target visits](visits.csv) average 7 days. The reference is 10.
A has three visits at 6 days each. B has one at 1 day. C and D have
one each at 14 and 9. Removing A alone leaves a mean of 8. Removing
B as well leaves 11.5, the first strict reversal. Change the floor to
three people and no permitted removal can reverse the claim.

## What the program measures

The mean weights each visit equally. The budget and optional retention
floor count distinct target IDs. At least one person must remain. Each
removal covers every target row with that ID. The reference stays fixed,
even for IDs present in both years. Use exact, case-sensitive text IDs
without surrounding whitespace. Blank and padded IDs in either group fail.
For row input supply group, measurement and ID in that order.

For a below claim, sum reference minus observation over each person's
visits. Reverse the sign for above. Removing the largest contributions
first minimises the remaining signed sum for each removal count, since
swapping in a smaller contribution cannot improve it. A negative sum
proves reversal. Zero is a tie. Equal contributions use first source
position. The reported mean follows this path and need not be the most
extreme possible mean. The first tie refers to this path only.

## Evidence and limits

Format 3 records the ID column, affected row numbers and survivor counts.
The standalone verifier builds survivor sets independently. Formats 1
and 2 remain for records. Embedded evidence includes the entire CSV.
Keep sensitive inputs private. The fixture uses invented IDs.
Retention alone says nothing about statistical significance or causation.
