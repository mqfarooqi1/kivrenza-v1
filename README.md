<a href="https://mqfarooqi1.github.io/kivrenza-site/"><img src="kivrenza_play/docs/kivrenza.png" width="96" alt="Kivrenza website"></a>

# Kivrenza v1.0

**Ask what would change the answer.** Kivrenza is a local statistical language for writing data claims, finding the smallest permitted change that reverses a claim, and replaying the resulting evidence.

[Website](https://mqfarooqi1.github.io/kivrenza-site/) · [Language guide](GUIDE.md) · [Reproduce a result](REPRODUCE.md)

This public source snapshot contains the v1.0 interpreter, VS Code extension, documentation, and synthetic examples. The original [Kivrenza licence](LICENSE) governs use and redistribution.

## Replay a claim

If you have authorisation under the licence, install from this checkout in a clean CPython 3.10 or newer environment. The base package has no third-party runtime dependencies.

```sh
python -m pip install .
kivrenza short.kvz --json
kivrenza short.kvz --portable-evidence example-proof.json
kivrenza-audit example-proof.json --csv reversal.csv --json
```

The bundled example compares mean waits of 9 and 10 days. Hypothetically removing one six-day observation raises the first mean to 10.5 days and reverses the comparison. The audit command checks the proof against the unchanged CSV.

## Documentation

- [Language guide](GUIDE.md) and [frozen syntax](SYNTAX_CANDIDATE.md)
- [Portable evidence](PORTABLE_EVIDENCE.md) and [reference verification](REPRODUCE.md)
- [VS Code extension](vscode/README.md) and [local playground](PLAYGROUND.md)
- [Support policy](SUPPORT.md), [known limits](KNOWN_LIMITS.md), and [migration guide](MIGRATION.md)
