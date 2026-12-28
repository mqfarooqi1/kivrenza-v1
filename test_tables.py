import csv
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
import sqlite3
import subprocess
import sys
import unittest

from kivrenza import run, run_cursor, run_table, table_rows

PROGRAM = Path("exchange.kvz").read_text(encoding="utf-8")
ROWS = [("001", Decimal(".10")), ("NA", Decimal(".30")), ("001", Decimal(".20")),
        ("NA", None), ("1", Decimal("-.05"))]
NAMES = ["account", "amount"]


class TableTests(unittest.TestCase):
    def test_python_and_cli(self):
        expected = list(table_rows(run("exchange.kvz")))
        self.assertEqual(list(table_rows(run_table(PROGRAM, NAMES, iter(ROWS)))), expected)
        out = subprocess.check_output([sys.executable, "-B", "kivrenza.py", "exchange.kvz", "--table"])
        self.assertEqual(list(csv.reader(out.decode().splitlines())), expected)
        self.assertEqual(expected[1:], [["001","3/10","3/20","2"], ["NA","3/10","3/10","1"],
                                       ["1","-1/20","-1/20","1"]])

    def test_sqlite(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("create table ledger(account text, cents integer)")
        db.executemany("insert into ledger values (?,?)",
                       [(a, int(x * 100) if x is not None else None) for a, x in ROWS])
        cursor = db.execute("""select account, case when cents is not null then
            printf('%s%d.%02d',case when cents<0 then '-' else '' end,abs(cents)/100,
            abs(cents)%100) end as amount from ledger order by rowid""")
        result = list(table_rows(run_cursor(PROGRAM, cursor)))
        self.assertEqual(result, list(table_rows(run("exchange.kvz"))))
        independent = db.execute("""select account,sum(cents),count(*) from ledger
            where cents is not null group by account order by sum(cents) desc,min(rowid)""")
        self.assertEqual([(a, Fraction(t)*100, Fraction(m)*100*int(n), int(n))
                          for a,t,m,n in result[1:]], [(a,t,t,n) for a,t,n in independent])
        self.assertTrue(db.in_transaction)

    def test_empty_and_collision(self):
        for suffix, evidence in [("", "source_count"), (" totals", "source_rows")]:
            program = PROGRAM.replace("reveal totals", "reveal") if suffix else PROGRAM
            report = run_table(program.replace("account", evidence), [evidence, "amount"], [])
            self.assertEqual(list(table_rows(report)), [[evidence, "total", "average", "_"+evidence]])

    def test_invalid_inputs(self):
        for columns, rows in [(NAMES, [("A", .1)]), (NAMES, [("A",)]),
                              (NAMES, [("A", Decimal("NaN"))]), (["x","x"], [])]:
            with self.assertRaises(ValueError):
                run_table(PROGRAM, columns, rows)
        with self.assertRaises(ValueError):
            run_table(PROGRAM.replace("sum(", "median("), NAMES, [])
        with self.assertRaises(ValueError):
            list(table_rows(run("profile.kvz")))

    def test_precision_and_order(self):
        amount = Decimal("12345678901234567890.0000000000000001")
        data = [("A,B", amount), ("x", None), ("A,B", 1)]
        report = run_table(PROGRAM.replace("reveal totals", "reveal"), NAMES, data)
        item = list(table_rows(report))[1]
        self.assertEqual(item, ["A,B", str(Fraction(amount)+1), str((Fraction(amount)+1)/2), "1, 3"])
