# Portable series provenance (0.56)

Use [unified audit](AUDIT.md) to verify this format alongside CSV evidence.

Export a canonical evidence document from the existing expression trace, then
verify it using a separate standard-library-only checker.

```sh
python kivrenza.py expression_history.kvz --provenance trace.json
python kivrenza_provenance_verify.py trace.json --program expression_history.kvz
```

Installed commands: `kivrenza` and `kivrenza-provenance-verify`. The exporter
does not overwrite existing files. Keep the original program and imported
modules beside it; source bytes, including line endings and comments, matter.

The `kivrenza.series-provenance/1` envelope contains exact means, signed
rational noise coefficients, selected source positions, source expressions,
their transitive scalar and function definitions, and selected output
positions. It contains SHA-256 fingerprints of the full source and every
loaded module, plus a digest of the canonical payload. Floating-point
standard deviations are omitted: they are derived from the coefficients.

The exporter takes its claims from the interpreter's evaluated trace. The
standalone checker independently parses source, computes exact fractions and
linear noise, replays adjacent-pair transformations, reconstructs the
selected dependency closure and compares the entire canonical envelope.
Copy just the checker to another Python 3.10+ environment to verify.
A modified claim with a recomputed digest still fails against unchanged
source.

## Scope and trust boundary

This is a bounded exact replay format for linear Gaussian series programs:
arithmetic using decimal literals, scalar declarations, pure named functions
and their decimal guards, adjacent-pair series transformations, local
function-only .kvz modules, and series displays followed by
`trace expressions`. Other language features (CSV, pipelines, conditionals,
probability statements, tables and direct function displays) are rejected,
not silently attested. Other history request types may accompany expression
traces, but their separate report structures are not included. Untraced
displays are evaluated, not attested.

The checker enforces source and evidence size limits, expression nesting,
rational size, module depth, and a replay step budget. The format covers
exact mathematical claims under the declared uncertainty model, not
authentic data collection, causal attribution, statistical calibration,
confidentiality, sandboxed execution of arbitrary programs, or a signature
from a trusted author. A source and evidence pair can be replaced together;
compare trusted source and module fingerprints obtained independently.
Optionally require the original program hash with
`--program-sha256 HEX`. Selected formulas and values can be sensitive.
