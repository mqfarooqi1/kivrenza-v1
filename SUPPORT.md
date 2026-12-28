# Kivrenza 1.0 support policy

Kivrenza 1.0 source is available in this public snapshot. Authorised use and
redistribution remain governed by the [Kivrenza licence](LICENSE).

## Supported workflow

| Component | 1.0 scope |
| --- | --- |
| Python | CPython 3.10 or newer. The release gate covers Linux on 3.10 and 3.14, and Windows and macOS on 3.14. |
| CLI, Python API and local playground | The documented commands, Python interfaces and frozen `.kvz` syntax. The base wheel has no third-party runtime dependency. |
| Evidence and certificates | The documented versioned formats, verified against their required original inputs and independently trusted digests where applicable. |
| VS Code and R | The v1.0 VSIX declares VS Code 1.85 or newer. The editor fixtures run against the packaged JavaScript. The base-R bridge uses an authorised Python installation and a copy of `kivrenza.R`. |
| Optional data | Arrow, Parquet, DuckDB and PostgreSQL are exercised in the Linux interop gate. The caller supplies the data or database connection. |

## Installation

From the authorised release checkout, create a clean environment with
`python -m venv .venv`. Activate it with `source .venv/bin/activate` on Linux
or macOS, or `./.venv/Scripts/Activate.ps1` in PowerShell. Then run:

```sh
python -m pip install .
python -c "from importlib.metadata import version; print(version('kivrenza-lang-prototype'))"
kivrenza demo.kvz --check
```

For an authorised wheel, replace `.` with its path. The 1.0 distribution is
`kivrenza_lang_prototype-1.0.0-py3-none-any.whl` and the version query above
should print `1.0.0`. Run examples from the corresponding release checkout or
provide your own `.kvz` and inputs. Start the local playground with
`kivrenza-play`. The editor package is
`vscode/kivrenza-language-1.0.0.vsix`. See the [migration guide](MIGRATION.md)
for upgrading an existing project.

## Reporting a problem

Report ordinary issues in the private repository or to the maintainer through
your existing private channel. Include the installed version, OS, Python
version, command, expected and actual result, and a small synthetic example
with its input files. Send suspected security or privacy defects directly to
the maintainer through a private channel. Keep credentials, personal data,
disclosure keys and unpublished reports out of issue attachments.

## Version policy

The current private release line receives compatibility fixes. Patch releases
preserve documented syntax and interfaces except where a security or correctness
fix requires a documented change. Minor releases add compatible capabilities.
A major version may change a documented interface and comes with migration
instructions. Keep the release and exact inputs that produced evidence you need
to replay. For a supported case, use [the reference gate](REPRODUCE.md) to
distinguish an installation problem from a result discrepancy.
