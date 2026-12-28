# Writing Kivrenza 0.4

See the [0.90 candidate syntax](SYNTAX_CANDIDATE.md) and the [migration guide](MIGRATION.md)
for the current private release candidate.

[Stream grouped CSV summaries and use reveal totals](SCALING.md).

[Profile retained rows and inspect diagnostic evidence](PROFILE.md).

[Validate by group or over time](VALIDATION.md).

[Train and evaluate a binary classifier](LEARN.md).

[Compare monthly forecasting models](FORECAST.md).

[Compare exposure groups and test sensitivity](INVESTIGATE.md).

[Set a probability requirement for a goal](RISK.md).

[Find a feasible target with achieve](GOALS.md).

[Change assumptions with simulate and compare the results](SIMULATE.md).

[Check input data with expect and quarantine](CONTRACTS.md).

[Formatting, input checks and shared syntax rules](TOOLING.md)

[Chart a grouped measure and inspect its evidence](CHARTS.md) in the Chart example.

[Explain a ranking and test first place](RANKING.md) in the Stability example.

[Connect two CSV files with a checked relationship](CONNECT.md) in the Connect example.

[Work with dates, text and missing values](VALUES.md) in the Tickets example.

[Build a table pipeline](PIPELINES.md) in the Sales example.

[Calculate and test each CSV row](ROWS.md) in the Rows example.

[Write functions and test decisions](FUNCTIONS.md) with the Functions example in the playground.

[0.12 exploratory comparisons](EXPLORE.md)

[0.11 subgroup comparisons](WITHIN.md)

[0.10 question syntax](ASK.md) | [Language guide](GUIDE.md)

**0.7 extension** | [Standardisation and population mix sensitivity](EFFECT.md)

**0.6 extension** · [Challenge a mean comparison](CHALLENGE.md)

[Language specification](SPEC.md) · [Executable examples and tests](test_spec.py)

Save UTF-8 text in a file ending in .kvz. Run it with Python 3.10 or later
from the repository directory. Each file uses one of three forms.

## 1. Test a claim against a CSV

    use "appointments.csv"
    group by year

    claim faster {
        mean(days["2026"]) < mean(days["2025"])
    }

    breakpoint faster {
        add up to 10 records at 40
    }

Run `python kivrenza.py demo.kvz`. The left group receives the extra rows.
The first failure is a tie at two added rows. Change both calls to median
and it takes four. The claim name after breakpoint must match exactly.
Group labels are strings even when they contain digits. CSV paths resolve
relative to the program. This form does not accept comments.

## 2. Describe uncertainty

    before : uncertain = 20 +/- 3
    after : uncertain = 15 +/- 4
    saved : estimate = before - after
    improved : probability = saved > 0

The pattern is `name : type = expression`. Each uncertain input describes
an independent normal variable with a mean and a standard deviation.
Reuse an input name in expressions to preserve its dependence. The example
gives a probability of about 84.13% under these assumptions. A probability
is a final output. See [uncertainty.kvz](uncertainty.kvz) for shared errors.

## 3. Compare alternative worlds

    world baseline {
        demand : uncertain = 100 +/- 10
        capacity : estimate = 110
    }

    world expanded extends baseline {
        capacity : estimate = 120
    }

    compare {
        spare : estimate = capacity - demand
        covered : probability = spare > 0
    }

Run `python kivrenza.py worlds.kvz` for a third world. Each child overrides
existing inputs with the same type. All worlds use the final comparison.
Changes are measured against the first world.

## Conventions

- Use lowercase keywords and descriptive snake_case names. Names are case-sensitive.
- Use four spaces inside braces for readability. Braces determine block boundaries.
- Put opening braces on header lines and closing braces on separate lines.
- In model and world files, write one declaration per line and use # for comments.
- Reference earlier inputs only. Use plain decimals, parentheses and strict < or > comparisons.
- Omit semicolons. Keep CSV, model and world programs in separate files.

Kivrenza is a domain-specific language interpreted by Python. Version 0.4
has no user-defined functions, loops or general-purpose imports.
