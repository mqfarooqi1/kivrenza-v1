# Choosing once under uncertainty (0.81)

If you can observe one input first, [compare the fixed decision with a
two-choice policy](CERTIFIED_ADAPTIVE.md).

Suppose a team must commit to an allocation before it knows two inputs.
If it could wait, it could choose the best feasible allocation for the
inputs that actually occur. How much could it lose by committing early?

Kivrenza measures that loss in **worst-scenario margin** units. At each
point, subtract the chosen allocation's smallest scenario margin from
the largest such margin available there. The result is regret. The
solver minimises its supremum across a closed rectangle, requiring the
chosen allocation to satisfy all constraints everywhere in that rectangle.

## A compromise that never wins locally

The [example](regret.example.json) requires exactly one of three choices.
Write t = 10(x - y). The three scenario margins are as follows.

| Choice | Normal | Stress | Cap | Worst regret over the unit square |
| --- | ---: | ---: | ---: | ---: |
| A | 10 + t | -t | 10 - y | 10 |
| B | t | 10 - t | 10 - y | 10 |
| C | 4 + t | 4 - t | -y | 6 |

A or B wins at every point after tie-breaking. At (1, 0), B scores
0 and C scores -6. At (0, 1), A scores 0 and C scores -6. The certificate
proves that C never falls more than 6 behind, and neither rival can match
that guarantee. Choosing only among the winners displayed on the map
would discard the best fixed choice.

## Reproduce the result

Run from the repository root with unused output paths. Review the sealed
family and substitute its independently approved SHA-256 digest for HASH.

    python -m kvz_regions seal regret.example.json --out family.plan
    python -m kvz_regions solve family.plan --trust-sha256 HASH --out family.map
    python -m kvz_regret family.plan family.map --trust-sha256 HASH --out fixed.proof
    python -m kvz_regret_verify family.plan family.map fixed.proof --trust-sha256 HASH

The installed commands are `kivrenza-regret` and `kivrenza-regret-verify`.
To restrict both inputs, pass the same options to the last two commands,
for example `--lower 1/5 1/7 --upper 9/10 6/7`. Equal endpoints can fix one
or both inputs. Coordinates must be in [0, 1]. The verifier checks the
requested box, tolerance and exact map bytes against the proof.

## Read a result

- **maximum** means the reported worst regret occurs at the witness.
- **supremum** means the exact bound can be approached but never reached.
  The limit lies on the closure of the named cell. Its actual decision may
  differ. Use the witness for a real example within `--tolerance` of the
  bound (default 1/1000). Tolerance only affects the witness.
- **no_common_decision** means every candidate fails somewhere. A different
  choice at each point might still work. Consult the [map](CERTIFIED_REGIONS.md)
  to distinguish that case from outright infeasibility.

For a solution, `values` gives the fixed allocation, `worst_regret` gives the
exact bound and `witness_optimum` gives the best local response at the
witness. Ties favour greater weighted scenario effects, then lower cost,
then lexicographically smaller quantities in variable ID order. Common
scenario baselines cancel in the weighted comparison.

## How the proof works

1. Recheck the complete region proof, including its relaxed integer frontier.
   Every discarded allocation has a replacement with no higher cost,
   no worse scenario effects and at least as good a tie-break rank.
   Such a replacement preserves uniform feasibility and cannot raise regret.
2. Check the four box corners for budget, floors and strict requirements.
   They suffice for affine constraints. The solver clips each map cell to
   the box and discards contacts confined to excluded boundaries.
3. In a cell the local optimum is affine. Regret is the maximum over
   scenarios of affine differences. Its supremum is found at a vertex of
   the clipped closure. The mean of each maximising face tests whether
   that face contains a real point of the cell.
4. The detached checker looks for a violating point using halfspace
   feasibility on the original cells. For an unattained bound it also
   rules out equality. Each frontier entry needs a failing corner or a
   reachable lower bound. A better-ranked rival must have a strictly
   worse bound. Evidence is ordered by the verified frontier. Indices
   start at zero. A lower bound alone need not give a rival's exact score.

The checker imports no search engine. It shares the map verifier, exact
arithmetic, candidate construction and geometry primitives with the solver.
The independent [audit](regret_audit.py) enumerates integer assignments
and intersects constraint lines directly without using map geometry for
its reference calculation. Run `python -B regret_audit.py` to reproduce
the [27 synthetic comparisons](regret_audit_results.json).

## Scope

This is a Python API and command-line feature for certified two-input
families. It optimises a single fixed allocation. It does not model the
probability of each input or allow changes after observing an input.
Work grows with frontier size, scenarios and cell vertices. The approved
work, time and proof-size limits still apply. A rejected or interrupted
run gives no decision guarantee. The result is conditional on the model
and the caller's trust in the approved family. External trials remain open.
