# Guarded execution (0.62)

Kivrenza can now run a trusted local program with a wall-clock deadline,
a compact-JSON report limit, optional logical-work accounting and
cancellation. Use this mode when calling the interpreter from a service,
agent, batch job or notebook that must distinguish an established answer
from an interrupted computation.

## Command line

    python kivrenza.py ask.kvz --guarded --timeout-ms 5000 --max-work 1000
    python kivrenza.py ask.kvz --guarded --max-work 0
    python kivrenza.py worlds.kvz --guarded --timeout-ms 5000
    python kivrenza.py sales.kvz --guarded --max-report-bytes 1000

Guarded execution is a distinct JSON output mode; do not combine it with
`--json`, evidence export, profiling, table output, or other output modes.
The deadline defaults to 30,000 milliseconds (range 1–600,000).
The report-size limit defaults to 8 MiB (range 1 byte–64 MiB).
The root program source is limited to 1 MiB in this mode. Other input
files and imported modules are not covered by this source-size limit.
A single worker is enforced, including for worlds; the usual
`--index-mib` setting applies. Unguarded execution is unchanged.

## Python API

```python
from threading import Event
from kvz_guard import guarded_run

cancel = Event()  # another thread can call cancel.set()
result = guarded_run("ask.kvz", timeout_ms=5_000,
                     max_work=1000, cancel_event=cancel)
if result["status"] == "completed":
    answer = result["report"]
else:
    print(result["status"], result["reason"])
```

The result's schema is `kivrenza.guarded-run/1`. Only a completed
result has a `report` key, whose value matches the ordinary interpreter
report exactly. The envelope is not evidence and must not be sent to
an evidence verifier in place of a separately exported evidence document.
The report's evidence fingerprints retain their original meanings.

| Status | Reasons | CLI exit |
| --- | --- | ---: |
| completed | finished | 0 |
| interrupted | deadline, cancelled, work_limit, report_limit | 3 |
| rejected | source_limit, unsupported_work_meter | 2 |
| failed | program_error, worker_exit, invalid_worker_response, supervisor_error | 2 |

A failed program may include a bounded diagnostic. When the worker exits
abnormally the supervisor emits no report. No partial answer or
"holds within limit" assertion can escape from an interrupted run.
The outcome carries the applied limits and observed elapsed milliseconds,
including worker cleanup. The compact report limit excludes the small
outcome envelope and CLI whitespace.

## Deterministic logical work

The optional `max_work` is admitted only for CSV comparison questions
(`ask`, including `within` or `explore`) and fixed-statistic
insertion breakpoints. It is not supported for Parquet, removal or paired
challenges, pipelines, worlds, effect models or other model programs.
Omit it to use the time and output limits for those programs. The
interpreter rejects unsupported metering before reading their data.

A logical unit is a reserved instrumented operation, **not** a CPU
instruction, byte of memory, or fixed amount of time. For a given
version and input, the ledger is deterministic.

| Ledger category | Charged units |
| --- | --- |
| observations | 1 per yielded input record, including unselected groups |
| partition_updates | 1 for each joint cell update, or 1 per separate explored dimension |
| distribution_entries | Entries reserved for root/local distribution processing, cell distribution scans, local rank-index sorting and deletion-range scans |
| fingerprint_parts | 1 for each top-level part reserved before hashing |
| measures | 1 per statistical measure evaluated in a root or qualifying cell |
| search_evaluations | 1 for each evaluator call inside the first-failure search |
| subgroups | 1 per subgroup reserved before auditing a partition |

Some charges are reserved in batches before an operation, so a budget
can stop below its numeric limit. If the next reservation does not fit,
nothing from that reservation is charged. `work.used` equals the sum of
`work.by_kind`; `next_charge` describes the refused reservation.
A deadline or external cancellation has `work: null`: the parent never
fabricates a ledger from a killed process. Without a requested work
budget, the ledger is also null. Counts are not an estimate of memory or
of the complexity of sorting, arithmetic, parsing or rendering.

## Process boundary and limitations

The parent supervises a single child using a monotonic clock and checks
a cancellation event. On deadline/cancellation it terminates and waits
for the actual child. The child incrementally encodes the compact JSON
report against the byte limit and writes a private temporary outcome;
the parent only reads it after successful exit and rejects malformed
or oversized protocol output. An invalid result is never committed.
The guard checks cancellation and deadline again before returning the
outcome. OS scheduling, process creation/termination, JSON parsing and
temporary-file cleanup can add latency beyond the requested deadline.

This is **not** an operating-system security sandbox. It is for trusted
local programs. It does not enforce total RAM, CPU time, per-input data
size, filesystem permissions, network isolation or rollback arbitrary
side effects. The report cap limits encoded output, not peak memory
during report construction. Do not use it as the sole security boundary
for untrusted tenant or AI-generated code. Evidence creation remains a
separate explicit operation.

## Reproduction

    python benchmark_guard.py --rows 20000 --output results.json
    python -m unittest test_guard -v

The synthetic benchmark compares complete guarded and ordinary reports
by canonical SHA-256, then checks exact-budget completion, one unit
short, a mid-ingestion stop, report overflow and deadline interruption.
On the recorded Windows/CPython 3.14.10 run, 20,000 rows, 31 measures
and a trillion virtual insertions required exactly 61,514 logical units.
A cap of 61,513 returned no report (the last three-part reservation did
not fit); a cap of 10,000 stopped after 10,000 input records. A one-byte
report cap and 10 ms deadline also produced report-free interruptions.
The observed deadline outcome took 30.6 ms including startup and cleanup.
These timings are observations on one machine, not service guarantees.
See [recorded results](benchmark_guard_results.json). The tests also
exercise real OS child termination/reaping, cancellation before launch,
failure, missing worker protocol and the installed package gate.
