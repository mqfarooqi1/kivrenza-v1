# From a measurement to a decision

Suppose a task used to take 20 minutes. Its new duration has a normal model
with mean 15 minutes and standard deviation 3 minutes. What is the probability
that the time saving exceeds 10%? Would it clear an 80% decision threshold?

Open **Functions** in the playground or save these two files side by side.

## metrics.kvz

```kivrenza
define improvement(current, previous) {
    return (previous - current) / previous
}
```

## decisions.kvz

```kivrenza
import "metrics.kvz"

define percent(rate) {
    return rate * 100
}

current : uncertain = 15 +/- 3
let previous = 20
let gain = percent(improvement(current, previous))
confidence : probability = gain > 10

when confidence > 0.80 {
    reveal "The model clears the threshold."
} otherwise {
    reveal "The model does not clear the threshold."
}
reveal gain
```

Run `python kivrenza.py decisions.kvz`. The expected saving is 25 percentage
points above zero, with a standard deviation of 15 percentage points.
The model gives an 84.13% chance of exceeding 10%. At 0.80 the first
message appears. Change 0.80 to 0.90 and the second appears.
The model and its probability stay the same.

## Reading the rules

- Use one statement per line. Bind a numeric expression once with `let`.
  A function has one return expression and can use parameters and earlier
  functions. Definitions cannot recurse. Calls share a budget of 10,000.
- Import a sibling .kvz file containing only imports and function definitions.
  The playground permits only bundled modules at every level.
- Arithmetic preserves shared uncertainty. Subtracting the same measurement
  from itself gives zero noise. Multiplying two noisy quantities or dividing
  by a noisy denominator exceeds the linear model.
- Compare exact quantities directly with `>` or `<`. For uncertain
  comparisons, name the probability first and compare it to a constant
  between 0 and 1. Equality fails either strict test.
- Branches contain `reveal` statements. Both branches undergo name checks.
  Only the selected branch evaluates its expressions. Use double quotes
  for messages. These statements apply to numeric model programs.
  CSV analyses and world comparisons retain their separate grammars.

## Reproduce the decision

In a UTF-8 shell run

```sh
python kivrenza.py decisions.kvz --json > report.json
python kivrenza.py decisions.kvz --verify report.json
```

The JSON records decisions by source line. A positive signed margin means
the test passed. For this example the margin is about 0.0413, or 4.13
percentage points. Outputs follow execution order. Verification recomputes
the report and compares the source and imported module hashes. Even a comment
change in metrics.kvz invalidates the saved report.

## Checked functions

Run `python kivrenza.py coverage.kvz`. The example computes the percentage
of submitted reports that were reviewed. Eighteen out of 24 gives 75.

The main program in [coverage.kvz](coverage.kvz) uses the public function.

```text
import "rates.kvz"

let reviewed = 18
let submitted = 24
let coverage = percent_of(reviewed, submitted)
reveal coverage
```

[rates.kvz](rates.kvz) checks the numerator and delegates division.

```text
import "ratios.kvz"

define percent_of(part, whole) {
    require part >= 0
    return 100 * ratio(part, whole)
}
```

[ratios.kvz](ratios.kvz) checks the denominator before division.

```text
define ratio(part, whole) {
    require whole > 0
    return part / whole
}
```

In the playground, open Coverage and change submitted to zero. The
error follows the calls from the main program to the failing rule.

```text
line 5: rates.kvz, line 5 in percent_of: ratios.kvz, line 2 in ratio: require whole > 0 failed
```

Each `require` compares a named parameter with a signed integer or
decimal literal using `<`, `<=`, `>`, `>=`, `==` or `!=`. Requirements
run in source order before the single final return. They stop on the
first failure. A parameter with nonzero uncertainty cannot pass a
requirement based on its average alone. Unchecked parameters retain
the existing arithmetic rules. The percentage example permits values
above 100 because it does not compare the two parameters with each other.

### Organising files

Imports resolve beside the main program. Each module is loaded once per
run, even if several files depend on it. Repeating an import within the
same file is an error. Circular imports report the chain. All functions
share one namespace, so use distinct names and declare dependencies
before calling their functions. Nested modules cannot run top-level
calculations or reveal data.

The JSON report includes a SHA-256 fingerprint for every loaded module.
A change to an indirect dependency changes its fingerprint even when
the computed result stays the same. Keep all source files with a saved
report so that a reviewer can recompute it.
