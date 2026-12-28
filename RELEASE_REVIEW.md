# Kivrenza 0.90 release review

This review covers the private candidate's interpreter, editor, local
playground, guarded and capability execution, adapters, and evidence exchange.
The review pairs inspection of these boundaries with local regressions and
clean-install CI. [NIST Secure Software Development Framework, PW.7 and PW.8](https://csrc.nist.gov/pubs/sp/800/218/final)

## Compatibility

The [candidate syntax](SYNTAX_CANDIDATE.md) pins 51 `.kvz` sources and the
VS Code grammar. The [migration matrix](MIGRATION.md) covers 13 original
examples across three historical releases and four archived evidence files.
Its tests check expansion, formatting, UTF-8 BOM and CRLF, and refreshing a
saved report after a source change. Existing strategy and evidence entry
points remain in the installed-wheel gate. CI covers the Python 3.10 floor
on Linux and Python 3.14 on Linux and Windows. The Linux release job also
exercises the Arrow, Parquet and DuckDB fixtures. PostgreSQL cursor handling
is tested with a supplied connection double. Live PostgreSQL requires the
dedicated `KIVRENZA_TEST_DSN` fixture.

## Security and privacy

| Surface | Reviewed behaviour and limits |
| --- | --- |
| Local playground | Listens on `127.0.0.1`, serves an asset allowlist, checks the exact Host and Origin on `/run`, and sends `Cache-Control: no-store`. Each run uses a new worker and the selected upload plus bundled in-memory inputs. The launcher is for personal, trusted inputs on the local machine. |
| Requests and reports | The request has an encoded size cap and an idle read timeout. The handler requires a single request length and rejects ambiguous framing. The worker applies the same input cap, stops before publishing an oversized encoded report and keeps stderr out of the HTTP response. The subprocess deadline covers computation. |
| Trusted CLI and editor | The ordinary CLI opens local inputs using the current user's access. Legacy claim and question paths keep their documented behaviour. Pipeline and module readers check sibling paths. The VS Code extension provides editor features without executing the program or reading linked data. |
| Guarded and capability execution | The guard supervises completion, timeout and report acceptance. Capability runs use an explicit byte snapshot bound to the approved inputs. Temporary files may contain inputs or reports while a job runs. These are application controls in processes under the current OS user. |
| Evidence and disclosure | Reports can contain labels, values and row IDs. Some export modes embed the input bytes when requested. Selective disclosure withholds unselected members and discloses the complete selected evidence, with counts and positions visible. Keep disclosure keys local and use an independently trusted verification root when sharing. |
| Data adapters | Arrow and Parquet consume caller-supplied inputs. SQL adapters use caller-owned connections, validate identifiers and project the requested columns. Database permissions and configuration remain with the connection owner. |

The playground request and encoded-output limits are covered by
`test_playground`. Existing regression tests cover approved-input bindings,
guarded interruption, evidence replay and selective-disclosure boundaries.
The worker limit bounds serialized output. Interpreter memory use and service
availability still depend on the workload and host. The standard-library
HTTP server is intended for local development use. [Python `http.server` documentation](https://docs.python.org/3/library/http.server.html)

Review report and evidence contents before moving them outside the workspace.
Keep a disclosure key in a directory restricted to its owner. The tool opens
the key file exclusively and requests owner-only permissions on POSIX.
Windows access depends on the directory's ACL. Downloaded outputs and OS
temporary storage are governed by the workstation's retention settings.
[Kivrenza evidence disclosure](DISCLOSURE.md) · [HTTP cache directives](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Cache-Control)

The review is scoped to the checked source, bundled examples and configured
test environments. Deployment, an independent audit and live database
verification are separate from this release gate.

```sh
python -B -m unittest -v test_release_candidate test_playground test_guard test_capabilities test_portable_evidence test_disclosure test_data
python -B check_portable_install.py
```
