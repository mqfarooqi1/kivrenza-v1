"""Benchmark validation with ten groups and a duplicate across the entire file."""
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
import tracemalloc

from kvz_pipeline import analyse

SOURCE = """take "input.csv"
expect {
    id is unique
    amount is money
}
on violation {
    quarantine
}
summarise by team {
    total = sum(amount)
}
reveal"""


def generate(base, size):
    with (base / "input.csv").open("w", encoding="ascii") as out:
        print("id,team,amount", file=out)
        for i in range(size):
            print(f"{i % (size-1)},T{i%10},0.10", file=out)


def measure(base, source, stream):
    start = perf_counter()
    result = analyse(source, base, stream=stream)
    elapsed = perf_counter() - start
    tracemalloc.start()
    analyse(source, base, stream=stream)
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    print("stream" if stream else "buffer", round(elapsed,3), "s", round(peak/2**20,3), "MiB", flush=True)
    return result


if __name__ == "__main__":
    with TemporaryDirectory(dir=".") as directory:
        base = Path(directory)
        generate(base, 10000)
        buffered = measure(base, SOURCE, False)
        streamed = measure(base, SOURCE, True)
        assert buffered == streamed
        generate(base, 100000)
        for unique in (True, False):
            source = SOURCE if unique else SOURCE.replace("id is unique", "")
            report = measure(base, source+" totals", True)["pipeline"]
            assert report["contract"]["accepted"] == (99998 if unique else 100000)
