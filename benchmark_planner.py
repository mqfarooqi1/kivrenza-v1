"""Run each paired comparison twice in fresh processes with alternating order."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from contextlib import nullcontext
from statistics import median
import hashlib
import json
import subprocess
import sys

from benchmark_batch import scalar
from kvz_performance import profile
from kvz_pipeline import analyse

PROGRAM = """take "data.csv"
summarise by team {
    revenue = sum(sales)
    average = mean(sales)
    volume = sum(units)
}
rank revenue descending
reveal totals"""


def worker(folder, mode):
    with patch("kvz_stream.dispatch", scalar) if mode == "scalar" else nullcontext():
        result = profile(lambda: analyse(PROGRAM, Path(folder)))
    digest = hashlib.sha256(json.dumps(result["report"]).encode()).hexdigest()
    print(json.dumps([digest, result["performance"]]))


def compare(folder, size, groups):
    with (folder/"data.csv").open("w", encoding="ascii") as out:
        print("team,sales,units", file=out)
        for i in range(size):
            print(f"T{i%groups},{i%900}.25,{i%11}", file=out)
    times = {"scalar": [], "auto": []}
    hashes = set()
    for mode in ("scalar", "auto", "auto", "scalar"):
        raw = subprocess.check_output([sys.executable, "-B", __file__, folder, mode])
        digest, stats = json.loads(raw)
        times[mode].append(stats["seconds"])
        hashes.add(digest)
        if mode == "auto":
            batches = stats["batches"]
    assert len(hashes) == 1
    print(size, groups, {k:round(median(v),4) for k,v in times.items()}, batches, flush=True)


if __name__ == "__main__":
    if len(sys.argv) == 3:
        worker(*sys.argv[1:])
    else:
        with TemporaryDirectory(dir=".") as folder:
            for n, groups in [(500,10),(10000,10),(100000,10),(300000,10),(300000,3000)]:
                compare(Path(folder), n, groups)
