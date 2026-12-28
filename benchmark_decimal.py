"""Compare integer cents from strictly two-place decimal text on a shared CSV."""
from decimal import Decimal
from fractions import Fraction
import csv
from pathlib import Path
import sqlite3
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

from kvz_pipeline import analyse

PROGRAM = """take "data.csv"
summarise by team {
    total = sum(amount)
}
reveal totals"""


def python_run(path):
    totals = {}
    with path.open(newline="") as f:
        for row in csv.DictReader(f):
            total, count = totals.get(row["team"], (0, 0))
            totals[row["team"]] = total + int(Decimal(row["amount"]) * 100), count + 1
    return totals


def sql_run(path):
    db = sqlite3.connect(":memory:")
    try:
        db.execute("create table ledger(team text, amount text)")
        with path.open(newline="") as f:
            rows = csv.reader(f)
            next(rows)
            db.executemany("insert into ledger values (?,?)", rows)
        return {k: (v, n) for k, v, n in db.execute(
            "select team,sum(cast(replace(amount,'.','') as integer)),count(*) from ledger group by team")}
    finally:
        db.close()


def vector_run(path):
    """Fixture-only vector experiment. All inputs have two decimal places."""
    import numpy as np
    labels, amounts = np.loadtxt(path, delimiter=",", skiprows=1, dtype=str, unpack=True)
    cents = np.char.replace(amounts, ".", "").astype(np.int64)
    if len(cents) != 100000 or cents.min() < -498 or cents.max() > 498:
        raise ValueError("outside benchmark fixture bounds")
    teams, groups, counts = np.unique(labels, return_inverse=True, return_counts=True)
    totals = np.zeros(len(teams), dtype=np.int64)
    np.add.at(totals, groups, cents)
    return {str(k): (int(v), int(n)) for k, v, n in zip(teams, totals, counts)}


def kivrenza_run(path):
    rows = analyse(PROGRAM, path.parent)["pipeline"]["rows"]
    return {r["values"]["team"]: (Fraction(r["values"]["total"])*100, int(r["source_count"]))
            for r in rows.values()}


if __name__ == "__main__":
    with TemporaryDirectory(dir=".") as folder:
        path = Path(folder) / "data.csv"
        with path.open("w", encoding="ascii") as f:
            print("team,amount", file=f)
            for i in range(100000):
                cents = i % 997 - 498
                sign = "-" if cents < 0 else ""
                print(f"T{i%10},{sign}{abs(cents)//100}.{abs(cents)%100:02}", file=f)
        expected = python_run(path)
        runs = [python_run, sql_run, kivrenza_run]
        try:
            import numpy
        except ImportError:
            print("Optional vector experiment skipped")
        else:
            runs.append(vector_run)
        for run in runs:
            times = []
            for _ in range(3):
                start = perf_counter()
                result = run(path)
                times.append(perf_counter()-start)
                assert result == expected
            print(run.__name__, round(median(times), 4), flush=True)
        script = Path(folder) / "compare.R"
        script.write_text("""
args <- commandArgs(TRUE)
times <- numeric(3)
for (i in 1:3) {
  start <- proc.time()[["elapsed"]]
  d <- read.csv(args[1], colClasses=c("character","character"))
  cents <- as.integer(sub(".", "", d$amount, fixed=TRUE))
  sums <- tapply(cents, d$team, sum)
  counts <- table(d$team)
  times[i] <- proc.time()[["elapsed"]] - start
}
cat(median(times), "\\n")
for (k in names(sums)) cat(k, sums[[k]], counts[[k]], "\\n")
""", encoding="ascii")
        lines = subprocess.check_output([sys.argv[1] if len(sys.argv)>1 else "Rscript",
                                         "--vanilla", script, path], text=True).splitlines()
        actual = {k: (int(v), int(n)) for k,v,n in (line.split() for line in lines[1:])}
        assert actual == expected
        print("base R", lines[0], "all totals and counts matched")
