"""Compare both Kivrenza execution paths on identical generated CSV records."""
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
import tracemalloc
import sys
from importlib.util import module_from_spec, spec_from_file_location

from kvz_pipeline import analyse

PROGRAM = """take "data.csv"
derive net = x * 1.25 - y
summarise by team {
    total = sum(net)
    average = mean(net)
}
rank total descending
reveal"""


def generate(base, n):
    with (base / "data.csv").open("w", encoding="ascii") as f:
        for i in range(n):
            if not i:
                print("team,x,y", file=f)
            print(f"T{i % 10},{i},2", file=f)


def measure(base, mode, previous=None):
    def run():
        if previous:
            return previous.analyse(PROGRAM, base)
        return analyse(PROGRAM + (" totals" if mode == "counts" else ""), base,
                       stream=mode != "buffered")
    times = []
    for _ in range(3):
        start = perf_counter()
        report = run()
        times.append(perf_counter() - start)
    tracemalloc.start()
    run()
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    print(mode, round(median(times), 4), "seconds", round(peak / 2**20, 3), "MiB", flush=True)
    return report


if __name__ == "__main__":
    with TemporaryDirectory(dir=".") as directory:
        base = Path(directory)
        generate(base, 10000)
        baseline = measure(base, "buffered")
        if len(sys.argv) > 1:
            spec = spec_from_file_location("previous", sys.argv[1])
            previous = module_from_spec(spec)
            spec.loader.exec_module(previous)
            historical = measure(base, "v0.29", previous)
            assert historical == baseline
        streamed = measure(base, "references")
        assert baseline == streamed
        measure(base, "counts")
        generate(base, 100000)
        result = measure(base, "counts")["pipeline"]["rows"]
        assert len(result) == 10
        for item in result.values():
            team = int(item["values"]["team"][1:])
            assert item["source_count"] == "10000"
            assert int(item["values"]["total"]) == (49995 + team) * 12500 - 20000
