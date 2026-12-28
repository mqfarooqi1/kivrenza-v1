"""Fresh-process benchmark with exact full-report parity against a prior engine."""
import argparse
import csv
import hashlib
import json
import platform
from pathlib import Path
import random
import statistics
import subprocess
import sys
import tempfile

MEASURES = ["mean", "sum", "median", "min", "max"] + [
    f"p{i}" for i in range(0,101,4)]
SCENARIOS = (("unique_percentiles", False, MEASURES), ("repeated_percentiles", True, MEASURES),
             ("mean_sum_control", False, ["mean", "sum"]))


def fixture(path, count, repeated):
    rng = random.Random(61)
    rows = [(year, (i % 31 if repeated else i) + offset)
            for year, offset in ((2026,0),(2025,11))
            for i in range(count//2)]
    rng.shuffle(rows)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(("year", "days"))
        writer.writerows((y, f"{v//100}.{v%100:02d}") for y,v in rows)


def write_program(path, measures, limit):
    # The saved benchmark fingerprint includes the original CRLF program bytes.
    lines = ['from "sample.csv"', f'ask {", ".join(measures)} of days by year',
             'is 2026 below 2025?', f'try up to {limit} more at 100000']
    path.write_bytes(("\r\n".join(lines)+"\r\n").encode("utf-8"))


def execute(engine, program):
    proc = subprocess.run([sys.executable, "-B", str(engine/"kivrenza.py"),
                           str(program), "--performance"], cwd=engine,
                          capture_output=True, check=True, text=True)
    output = json.loads(proc.stdout)
    canonical = json.dumps(output["report"], sort_keys=True, separators=(",", ":")).encode()
    perf = output["performance"]
    return hashlib.sha256(canonical).hexdigest(), {
        "seconds": perf["seconds"], "process_peak_bytes": perf["process_peak_bytes"],
        "rank_index": perf.get("rank_index"), "frequency_index_seconds":
            perf["stage_seconds"].get("frequency_index", 0)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--rows", type=int, default=20000)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.rows < 2 or args.rows % 2 or args.repeats < 1:
        parser.error("rows must be positive and even; repeats must be positive")
    engines = {"baseline": args.baseline.resolve(), "candidate": Path(__file__).resolve().parent}
    result = {"python": platform.python_version(), "platform": platform.system(),
              "machine": platform.machine(), "rows": args.rows, "repeats": args.repeats,
              "source_sha256": {k:hashlib.sha256((v/"kivrenza.py").read_bytes().replace(b"\r\n", b"\n")).hexdigest()
                                for k,v in engines.items()}, "scenarios": {}}
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        for label, repeated, measures in SCENARIOS:
            data = root/"sample.csv"
            fixture(data, args.rows, repeated)
            program = root/"bench.kvz"
            write_program(program, measures, 5000)
            runs = {key: [] for key in engines}
            hashes = set()
            for i in range(args.repeats):
                order = list(engines) if i%2 == 0 else list(reversed(engines))
                for key in order:
                    digest, perf = execute(engines[key], program)
                    hashes.add(digest)
                    runs[key].append(perf)
                    print(f"{label} {key} run {i+1}: {perf['seconds']:.4f}s", file=sys.stderr, flush=True)
            if len(hashes) != 1:
                raise RuntimeError(f"full report mismatch: {label}")
            medians = {k:statistics.median(x["seconds"] for x in v) for k,v in runs.items()}
            result["scenarios"][label] = {
                "measures":len(measures), "data_sha256":hashlib.sha256(data.read_bytes()).hexdigest(),
                "report_sha256":hashes.pop(), "runs":runs, "median_seconds":medians,
                "speedup":medians["baseline"]/medians["candidate"]}
    rendered = json.dumps(result, indent=2)+"\n"
    if args.output:
        with args.output.open("x",encoding="utf-8") as f:
            f.write(rendered)
    print(rendered)


if __name__ == "__main__":
    main()
