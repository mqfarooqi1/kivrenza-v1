# How can profit reach 5000?

[Set a probability requirement for a goal](RISK.md).

Open **Goals** in the playground or run `python kivrenza.py achieve.kvz`.
The six fictional transactions in [sales.csv](sales.csv) have total
revenue of 9300 and cost of 5780. Profit starts at 3520.

```kivrenza
take "sales.csv"
derive profit = revenue - cost

achieve profit >= 5000 {
    adjust revenue
    adjust cost
    limit change to 20%
}

find smallest change
explain solution
visualise alternatives
```

| Plan | Revenue change | Cost change | Profit | Outcome |
| --- | ---: | ---: | ---: | --- |
| Original | 0% | 0% | 3520 | Short by 1480 |
| Combined | +9.814324% | -9.814324% | 5000 | Optimal |
| Revenue alone | +15.913978% | 0% | 5000 | Feasible |
| Cost alone | 0% | -20% | 4676 | Short by 324 |

Percentages in the table are rounded. Kivrenza uses exact fractions and
recomputes the selected plan against every retained record.

## What smallest means

The objective minimises the largest absolute percentage change across
the named inputs. It gives a revenue increase and a cost reduction equal
weight. It does not minimise money spent or the number of inputs changed.

If each change is at most a fraction r, profit can improve by at most
9300r + 5780r. Dividing the 1480 gap by 15080 gives 37/377. Raising
revenue and reducing cost by this fraction reaches the bound, so a
smaller maximum adjustment cannot work.

Try changing 5000 to 7000. At 20% the best attainable profit is 6536.
Kivrenza reports infeasible and a gap of 464. Change the target to 3000
and the original already meets it. Every adjustment is zero.

## Rules

- Use a take pipeline. Apply fills before deriving values. Input contracts,
  joins and filters determine which rows participate. The row set remains
  fixed throughout the comparison.
- Specify one bound, >= or <=, on the sum of the final derived column.
  Use arithmetic derivations only. Multiplying two adjustable terms or
  dividing by an adjustable term is rejected, including indirect references.
  Multiplication by a fixed column or constant is allowed.
- Name distinct numeric inputs with adjust. Each receives one signed
  percentage applied to all its retained values. Zero values remain zero.
  A positive adjustment makes negative values more negative.
- Specify one shared limit from 0% to 100%. Adjustments can be fractional.
  End the block with find smallest change on the following line.
  Optionally append explain solution, visualise alternatives and reveal
  in that order. The goal ends the pipeline.
- The alternatives change one input alone. An infeasible alternative
  shows the best total under the cap. A flat input stays unchanged.
  The chart compares totals. Select a bar to read the exact value.

## Checking a plan

In a UTF-8 shell run

```sh
python kivrenza.py achieve.kvz --json > plan.json
python kivrenza.py achieve.kvz --verify plan.json
```

The JSON report stores exact percentages, contributions, the recomputed
total and remaining gap in pipeline.goal. Inspect its status for optimal,
already met or infeasible. An infeasible goal is a valid calculation,
so --check can succeed. The original CSV is unchanged. The plan describes
the supplied arithmetic model and does not establish real-world feasibility.
