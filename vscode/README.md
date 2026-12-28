# Kivrenza for VS Code 1.0

Open a .kvz file to enable highlighting, local diagnostics and code navigation.
The extension uses the built-in VS Code JavaScript runtime. It does not execute
Kivrenza programs, launch Python, read linked CSVs or send document contents
to remote services.

## Install from a checkout

    python vscode/build.py
    code --install-extension vscode/kivrenza-language-1.0.0.vsix

Alternatively select Extensions > Install from VSIX in VS Code.
Open uncertainty.kvz. On the saved expression press F12 on old to jump
to its declaration. Hover over uncertain for the definition of its two
parameters. Type Ctrl+Space after a colon for type suggestions. Use
Format Document to indent blocks and regularise declaration spacing.

## Scope

This release provides lightweight static checks for delimiter pairing,
declaration syntax and types, duplicate variables, parent worlds, overrides
claim references, mismatched statistics and invalid percentiles. It is not a complete parser. Use the CLI for full
validation and data-dependent errors. Prefer one declaration per line.
Within compare, navigation to an inherited input points to its original
baseline definition. Format Document preserves expression contents.

## Other editors

Run node vscode/server.js with Node 18+ as a stdio language server.
Configure the client for Kivrenza files with full-document synchronisation.
The extension and server share core.js. VS Code calls it directly, so
there is no background language server process inside the extension.

## Developer checks

    node vscode/test.js
    python -m unittest

The Node test exercises bundled examples, formatting, completion,
diagnostics, hover, definition and the JSON-RPC protocol.

## Measure diagnostics

In an ask statement, use Quick Fix on a suggested measure to replace
only that token. AX101 covers unknown measures, AX102 duplicates,
AX103 empty entries and AX104 invalid percentiles. Ambiguous spellings
receive no automatic correction.
