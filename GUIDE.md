<a href="README.md"><img src="kivrenza_play/docs/kivrenza.png" width="72" alt="Kivrenza home"></a>

[Propose a safer measurement mix and evaluate it on fresh cases](CERTIFIED_STRATEGY.md).
[Explain a repair's binding cost caps and replay its smallest holdout reversal](CERTIFIED_STRATEGY_EXPLANATION.md).

[Detect workload changes and check whether reordering could save money](CERTIFIED_SHIFT.md).

[Choose a measurement order using costs and observed frequencies](CERTIFIED_COST.md).

[Decide whether to stop measuring or take a second reading](CERTIFIED_SEQUENTIAL.md).

[Find the measurement precision required to meet a target](CERTIFIED_PRECISION.md).

[Handle inaccurate, partial or missing readings](CERTIFIED_MEASUREMENTS.md).

[Decide which input to observe and when to switch allocations](CERTIFIED_ADAPTIVE.md).

[Choose one allocation across a range of assumptions](CERTIFIED_REGRET.md).

[Measure how far assumptions can move before the decision changes](CERTIFIED_RESILIENCE.md).

[Find the best decision for any pair of assumptions](CERTIFIED_REGIONS.md).

[Certify optimal decisions across continuous ranges of assumptions](CERTIFIED_SENSITIVITY.md).

[Repair an approved decision proof after mathematical changes](CERTIFIED_REPAIR.md).

[Certify multi-level elimination forests and complete conditioned frontier messages](CERTIFIED_JUNCTIONS.md).

[Separate connected resource graphs and verify reusable conditional proofs](CERTIFIED_SEPARATORS.md).

[Decompose resource systems and verify global frontier composition](CERTIFIED_DECOMPOSITION.md).

[Combine signed rows and independently verify integer cuts and their dependencies](CERTIFIED_MULTI_CONSTRAINTS.md).

[Propagate integer constraints and independently verify irreducible conflicts](CERTIFIED_CONSTRAINTS.md).

[Certify optimal bounded-integer and binary allocations under signed resource constraints](CERTIFIED_INTEGER_OPTIMIZATION.md).

[Prove scalable exact binary optimization with independently verified pruning](CERTIFIED_OPTIMIZATION.md).

[Synthesize and independently verify robust decisions across uncertain scenarios](CERTIFIED_DECISIONS.md).

[Run independently verifiable factorial counterfactual experiments](CERTIFIED_COUNTERFACTUALS.md).

[Explain and independently verify changes between certified revisions](CERTIFIED_REVISIONS.md).

[Refresh a certified workflow incrementally](INCREMENTAL_WORKFLOWS.md).

[Export and verify portable evidence from CLI, Python, R or the playground](PORTABLE_EVIDENCE.md).

[Selectively disclose and verify approved evidence members](DISCLOSURE.md).

[Build portable multi-analysis evidence collections](COLLECTIONS.md).

[Verify multi-measure comparisons and choose one audit command for existing evidence](AUDIT.md).

[Export and independently verify exact series provenance](PROVENANCE.md).

[Choose between from, use and take](SYNTAX-REVIEW.md).

[Exchange grouped results with Python, R and SQLite](INTEROP.md).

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

# Kivrenza | Language guide

[Trace saved series and their inputs](HISTORY.md), including [the scalar expressions and uncertainty coefficients behind a selected result](HISTORY.md#trace-expressions).

Start with [two-input functions](GROWTH.md), then [reuse a series and inspect nested calls](CHANGES.md).

Start with [your first question](ASK.md) or [the example file](ask.kvz).
For the interactive website, extract the checkout, run `python -m kivrenza_play`
and click the Kivrenza logo. You can also open kivrenza_play/docs/index.html
directly. The slider runs offline and needs no installation.

| If you want to... | Read | Try |
|---|---|---|
| Rank separate splits and check one-row sensitivity | [Explore](EXPLORE.md) | [explore.kvz](explore.kvz) |
| Check for a reversal inside subgroups | [Within](WITHIN.md) | [within.kvz](within.kvz) |
| Compare several measures in one scan | [Questions](ASK.md) | [ask.kvz](ask.kvz) |
| Find the first failing observation | [Syntax](SYNTAX.md) | [demo.kvz](demo.kvz) |
| Test combined missing and corrected data | [Counterexamples](CHALLENGE.md) | [challenge.kvz](challenge.kvz) |
| Propagate a shared source of uncertainty | [Model semantics](SPEC.md) | [uncertainty.kvz](uncertainty.kvz) |
| Compare scenarios | [Worlds](SPEC.md) | [worlds.kvz](worlds.kvz) |
| Adjust a binary comparison | [Standardisation](EFFECT.md) | [effect.kvz](effect.kvz) |
| Run analyses from another tool | [Python, R and SQLite](INTEROP.md) | [Data adapters](DATA.md) |
| Get editor assistance | [VS Code](vscode/README.md) | [Playground](PLAYGROUND.md) |

This is an experimental language. Check the assumptions behind any comparison
before applying it to real data. The example datasets are synthetic.
