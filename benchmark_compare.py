"""Compare end-to-end CSV grouping in warm interpreters, including SQL import."""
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
    total = sum(cents)
}
reveal totals"""


def python_run(path):
    totals = {}
    with path.open(newline="") as f:
        for row in csv.DictReader(f):
            total, count = totals.get(row["team"], (0, 0))
            totals[row["team"]] = total + int(row["cents"]), count + 1
    return totals


def sql_run(path):
    db = sqlite3.connect(":memory:")
    try:
        db.execute("create table ledger(team text, cents integer)")
        with path.open(newline="") as f:
            rows = csv.reader(f)
            next(rows)
            db.executemany("insert into ledger values (?,?)", rows)
        return {k: (v, n) for k, v, n in db.execute(
            "select team,sum(cents),count(*) from ledger group by team")}
    finally:
        db.close()


def kivrenza_run(path):
    rows = analyse(PROGRAM, path.parent)["pipeline"]["rows"]
    return {r["values"]["team"]: (int(r["values"]["total"]), int(r["source_count"]))
            for r in rows.values()}


if __name__ == "__main__":
    with TemporaryDirectory(dir=".") as folder:
        path = Path(folder) / "data.csv"
        with path.open("w", encoding="ascii") as f:
            print("team,cents", file=f)
            for i in range(100000):
                print(f"T{i%10},{i%997-498}", file=f)
        expected = python_run(path)
        for run in (python_run, sql_run, kivrenza_run):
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
  d <- read.csv(args[1], colClasses=c("character","integer"))
  sums <- tapply(d$cents, d$team, sum)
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
