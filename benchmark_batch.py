"""Compare identical reports using the scalar and adaptive streaming paths."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from kvz_performance import profile
from kvz_pipeline import analyse

SOURCE = """take "data.csv"
summarise by team {
    total = sum(amount)
    average = mean(amount)
}
rank total descending
reveal totals"""


def scalar(reader, *_):
    return enumerate(reader, 1)


def measure(base):
    result = profile(lambda: analyse(SOURCE, base))
    print(result["performance"], flush=True)
    return result["report"]


if __name__ == "__main__":
    with TemporaryDirectory(dir=".") as folder:
        base = Path(folder)
        with (base / "data.csv").open("w", encoding="ascii") as out:
            print("team,amount", file=out)
            for i in range(1000000):
                cents = i % 997 - 498
                sign = "-" if cents < 0 else ""
                print(f"T{i%10},{sign}{abs(cents)//100}.{abs(cents)%100:02}", file=out)
        with patch("kvz_stream.dispatch", scalar):
            baseline = measure(base)
        adaptive = measure(base)
        assert baseline == adaptive
        assert sum(int(item["source_count"]) for item in adaptive["pipeline"]["rows"].values()) == 1000000
        print("Million-row reports matched")
