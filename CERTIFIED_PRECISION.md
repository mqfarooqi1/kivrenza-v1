# How accurate must a reading be? (0.84)

When a single reading is insufficient, [sequential decisions](CERTIFIED_SEQUENTIAL.md)
can identify which readings require a second measurement.

Start with a maximum acceptable shortfall. Kivrenza finds the largest
measurement error that still lets a single switching rule meet it.
The rule observes x or y, chooses between two allocations and respects
all constraints for every true input pair and every allowed reading.

Shortfall means [regret](CERTIFIED_REGRET.md) in worst-scenario margin
units. Compare the chosen allocation with the best feasible choice at
the same true inputs. For an instrument whose error is already known,
[uncertain measurements](CERTIFIED_MEASUREMENTS.md) instead finds the
smallest possible worst regret.

## Try the two-choice example

Use unused output paths. Replace HASH with the independently approved
digest of the sealed [example family](adaptive.example.json).

    python -m kvz_regions seal adaptive.example.json --out family.plan
    python -m kvz_regions solve family.plan --trust-sha256 HASH --out family.map
    python -m kvz_precision family.plan family.map --trust-sha256 HASH --max-regret 1 --out precision.proof
    python -m kvz_precision_verify family.plan family.map precision.proof --trust-sha256 HASH --max-regret 1 --check-scale 2/15

The rule observes **x**. Choose A when the reading is at most 7/15,
and B otherwise. The largest symmetric error is **±2/15** in input
units. The proof also rules out meeting the target by observing only y.

Change the final option to `--check-scale 1/7`. The certificate still
verifies, but the proposed sensor fails. The switch would have to be at
least 10/21 and at most 16/35. Those requirements are incompatible.
Applications must check **policy.accepted** before using a rule.
A successful verification exit code only confirms the certificate.

## Read the result

| Status | Meaning |
| --- | --- |
| maximum | The exact limit is allowed. A zero maximum requires an exact reading. |
| supremum | Only smaller scales work. The default example rule uses half the limit. |
| unbounded | A fixed allocation meets the target without a measurement. |
| impossible | Even an exact reading cannot meet the target with the allowed rule. |

In the [strict example](precision_open.example.json), run the same steps
with fresh outputs and its own approved hash. At target 1, the limit is
1/4 and is excluded. At true x = 3/4, A violates a strict constraint.
At true x = 1/4, B violates one. Both states can produce the same reading
of 1/2 at that error. Either tie assignment would fail. With
`--check-scale 249/1000`, a switch at 1/2 works.

## Choose the query

- `--max-regret` is required. Use an exact nonnegative number such as
  `1`, `0.5` or `1/3`.
- `--axis auto` compares x and y. Use `--axis x` or `--axis y` to
  constrain the available instrument. An inclusive maximum wins a tie
  against an open limit. Remaining ties prefer x.
- `--weights UNDER OVER` defaults to `1 1`. A scale s allows an
  under-reading of UNDER times s and an over-reading of OVER times s.
  One weight may be zero. With `--weights 2 1` the two-choice example
  gives scale 4/45, directional limits 8/45 and 4/45, and switch 19/45.
- `--lower X Y` and `--upper X Y` restrict the true inputs to a closed
  box within the unit square. Both default to the full-domain endpoints.
- Repeat query options when checking. Only `--check-scale` can change
  without a new proof. This lets one certificate test multiple instruments.

The installed commands are `kivrenza-precision` and
`kivrenza-precision-verify`. The Python functions are
`kvz_precision.solve_precision` and `kvz_precision_verify.verify_precision`.
Both accept plan and map bytes, `trusted_sha256`, `max_regret`, optional
`weights`, `axis`, `lower`, `upper` and `cancel_event`. The checker takes
the proof bytes first and accepts `check_scale`. Pass numbers as strings.

## Why the bound is tight

For each candidate, the solver finds the first and last true coordinates
where it could violate a requirement or exceed the target. On a map cell
each violation is a linear inequality. Clipping the cell gives the limits
of these unsafe coordinates, including limits approached only from inside.

Let L be the furthest a safe left allocation can extend and R the earliest
a safe right allocation can start. With directional weights u and v and
measurement scale s, a threshold t must satisfy

    R + v*s <= t <= L - u*s

There is room for a switch only when (u + v) times s is at most L − R.
At equality, at least one allocation must cover its boundary. The checker
tests both endpoints on the original map. It also checks a violation witness
for each candidate on each side, proving no candidate could extend further.
It imports no threshold search engine. The map verifier, exact arithmetic
and side evaluation are shared with the earlier decision tools.

## Evidence and scope

The [audit](precision_audit.py) checks 36 analytic solutions and compares
100 proposed scales on 27 other synthetic families with the forward
solver. Run `python -B precision_audit.py` to reproduce the
[results](precision_audit_results.json).

On the [25-variable example](regions.example.json), target 7 gives a
maximum symmetric error of 1/30 on y and a threshold of 19/30. The
forward solver gives worst regret 7 at this bound and 7.001 when the
error increases by 0.0001.

These results assume one observation, one threshold, deterministic
error bounds and the approved model. A physical sensor still needs
independent calibration. Model work, proof-size and time limits apply.
An interrupted or rejected computation establishes no precision guarantee.
