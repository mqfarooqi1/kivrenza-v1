# Kivrenza 1.0 known limits

| Surface | Limits and interpretation |
| --- | --- |
| Local playground | A request or encoded report is limited to 4,500,000 bytes. A program can contain up to 24,000 characters and an uploaded CSV up to 2,000,000 UTF-8 bytes. The worker deadline and request idle timeout are 12 seconds. It is a loopback tool for a trusted workstation. |
| Tabular execution | Buffered `take` and numeric `each` handle up to 10,000 rows. Eligible `reveal totals` summaries and streamed comparisons can process larger inputs. Distinct values, groups, and retained evidence affect memory. |
| Guarded execution | The default deadline is 30 seconds and the default compact report limit is 8 MiB. Configurable ceilings are 600 seconds and 64 MiB. The root source limit is 1 MiB. Cancellation, exhausted work, or a report cap can interrupt a calculation before an answer is committed. |
| Capabilities and evidence | Capability runs accept up to 64 named assets and 16 MiB total input, with individual CSVs up to 8 MiB. Portable evidence snapshots have a separate 128-file and 32,000,000-byte total limit. Verification covers the declared claim and input bindings. |
| Certified optimisation | Each solver and proof format has its own model, proof and work limits. The bounded integer approval format allows up to 32 variables and 16 scenarios, with a proof ceiling of 8 MiB and a work ceiling of 200,000 nodes. Exhausting a limit leaves the claim unresolved. |
| Uncertainty and strategy | Gaussian estimates rely on the model assumptions and use platform floating point for probabilities. Shift and holdout claims depend on representative observations and the declared sampling assumptions. Strategy approval stays with the operator. |
| Privacy and containment | Reports and evidence can contain exact values, labels, row references, model details and opt-in raw data. Selective disclosure hides unselected members while exposing the full selected evidence. Guarded execution supervises application work under the current OS account. |
| Interchange | Optional Arrow, Parquet and SQL adapters require their respective dependencies. The SQL adapters use caller-owned connections. R interoperability requires base R and the selected Python interpreter. |

The reference suite uses bundled synthetic inputs. Historical benchmark times,
memory measurements and speedups describe their original machines. The release
gate checks their portable output fingerprints and deterministic counters.
The [release review](RELEASE_REVIEW.md) gives the security and privacy scope.
