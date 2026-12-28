"""Run a repeatable in-memory pipeline benchmark with an exact result check."""
from fractions import Fraction
from statistics import median
from time import perf_counter
from kivrenza_play import execute


def benchmark(size, repeats=5):
    data = "team,x,y\n" + "".join(f"T{i%10},{i},2\n" for i in range(size))
    request = dict(source='''take "timing.csv"
derive net = (x * 1.25 - y) / 2
summarise by team {
    total = sum(net)
}
rank total descending
reveal''', upload=dict(name="timing.csv", content=data))
    samples = []
    for _ in range(repeats+1):
        start = perf_counter()
        result = execute(request)["pipeline"]["rows"]
        samples.append(perf_counter()-start)
        actual = sum(Fraction(row["values"]["total"]) for row in result.values())
        if len(result) != 10 or actual != Fraction(5*size*(size-1),16)-size:
            raise AssertionError("unexpected benchmark result")
    return median(samples[1:])


if __name__ == "__main__":
    for size in (1000, 10000):
        print(f"{size} rows, median of 5: {1000*benchmark(size):.2f} ms")
