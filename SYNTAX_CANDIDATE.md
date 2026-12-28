# Kivrenza 0.90 candidate syntax

The 0.90 private candidate freezes the syntax accepted by v0.89 for the
listed language forms. The examples and references below define the
candidate surface. Changes to accepted forms or to the meaning of a
working program require a syntax review and a migration check.

## Source rules

- Use UTF-8 with an optional initial BOM. `.kvz` is the source suffix.
- Keywords are case-sensitive. Use ASCII identifiers made up of letters,
  digits and underscores, starting with a letter or underscore. Avoid Python
  reserved words in portable examples.
- `#` starts a comment outside a double-quoted string. Use one statement per
  line in line-based forms. Preserve braces and statement order. Use four
  spaces for block indentation when formatting.
- Numeric expressions use the operations and value types defined for their
  form. Exact decimals and strict comparisons preserve existing behaviour.
  In a strict removal challenge a tie alone does not reverse the claim.

## Program forms

| Opening | Candidate form | References |
| --- | --- | --- |
| `use "file.csv"` | Named claim, insertion breakpoint, removal challenge or standardised effect | [Specification](SPEC.md), [removal](REVERSAL.md), [effect](EFFECT.md) |
| `from "file.csv"` | Direct question, subgroup comparison, short removal challenge or matched-pair analysis | [Questions](ASK.md), [within](WITHIN.md), [explore](EXPLORE.md), [short syntax](SHORT.md), [paired](PAIRED.md) |
| `take "file.csv"` | Table pipeline, input contracts, grouped measures, comparisons and analytical reports | [Pipelines](PIPELINES.md), [contracts](CONTRACTS.md), [guide](GUIDE.md) |
| `world NAME {` | Baseline and inherited worlds followed by a comparison | [Worlds specification](SPEC.md#3-worlds) |
| Declarations, `define`, `import`, `let`, `each` or `when` | Uncertainty models, functions, row blocks, series and decisions | [Expressions](SPEC.md#2-uncertainty-models), [functions](FUNCTIONS.md), [rows](ROWS.md), [series history](HISTORY.md) |

The [candidate manifest](release_candidate.json) pins all 51 `.kvz` sources
in the reference corpus, their detected forms, their formatted spellings
and the VS Code language definitions. It also pins the input bytes and
results used for legacy replay. The [tooling reference](TOOLING.md) covers
`--inspect`, `--format` and `--check`.

The strategy and certificate commands retain their versioned JSON formats.
`kivrenza strategy explain` and `kivrenza strategy verify-explanation` are
command-line entry points. The archive record keeps their earlier [strategy
explanation walkthrough](CERTIFIED_STRATEGY_EXPLANATION.md) reproducible.

```sh
python -B -m unittest -v test_release_candidate test_spec test_source test_frontend
```
