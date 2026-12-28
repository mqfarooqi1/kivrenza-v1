"""Backend parity, exact ranks and single-pass CSV tests."""
import hashlib
import importlib.util
import os
import sqlite3
import tempfile
import unittest
from collections import Counter
from fractions import Fraction as F
from pathlib import Path
from unittest.mock import Mock

import kivrenza

ROOT = Path(__file__).resolve().parent
CLAIM = (ROOT/"demo.kvz").read_text()
ROWS = [(2025,18),(2025,22),(2026,8),(2026,10),(2026,12),(2026,10)]
EXPECTED = kivrenza.run_rows(CLAIM, ROWS)


class DataTests(unittest.TestCase):
    def test_digest_and_multiline(self):
        with tempfile.TemporaryDirectory() as tmp:
            raw = b'\xef\xbb\xbfyear,days,extra\r\n2025,18,"a\nb"\n2025,22,x\n2026,8,x\n2026,10,x\n2026,12,x\n2026,10,x'
            (Path(tmp)/"appointments.csv").write_bytes(raw)
            actual = kivrenza.run_text(CLAIM, base_dir=tmp)
            self.assertEqual(actual,dict(EXPECTED,csv_sha256=hashlib.sha256(raw).hexdigest()))

    def test_compressed_rank(self):
        f = Counter({F(1):10**9,F(5):10**9})
        q = kivrenza.quantile_curve(f,50,F(8))
        self.assertEqual((q(0),q(1)), (3,5))

    def test_cursor_batches(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("CREATE TABLE visits(year,days)")
        db.executemany("INSERT INTO visits VALUES(?,?)",ROWS)
        self.assertEqual(kivrenza.run_duckdb(CLAIM,db,"visits",batch_size=1),EXPECTED)
        pg = Mock(autocommit=False)
        cursor = pg.cursor.return_value
        cursor.fetchmany.side_effect = [ROWS[:3], ROWS[3:], []]
        self.assertEqual(kivrenza.run_postgres(CLAIM,pg,"visits",schema="lab",batch_size=3),EXPECTED)
        cursor.execute.assert_called_once_with('SELECT "year", "days" FROM "lab"."visits"')
        cursor.close.assert_called_once()
        pg.commit.assert_not_called()

    def test_errors(self):
        db=Mock()
        for table,size in [("a.b",4), ("bad name",2), ("t",0), ("t",True)]:
            with self.assertRaises(ValueError):
                kivrenza.run_duckdb(CLAIM,db,table,batch_size=size)
        db.execute.assert_not_called()
        db.autocommit=True
        with self.assertRaises(ValueError):
            kivrenza.run_postgres(CLAIM,db,"visits")
        db.autocommit=False
        c=db.cursor.return_value
        c.fetchmany.side_effect=[[(2026,None)]]
        with self.assertRaises(ValueError):
            kivrenza.run_postgres(CLAIM,db,"visits")
        c.close.assert_called_once()

    def test_arrow_protocol(self):
        batch=Mock(spec=["schema","column"])
        batch.schema.get_field_index.side_effect=["year","days"].index
        batch.column.side_effect=lambda i: Mock(to_pylist=lambda:[row[i] for row in ROWS])
        self.assertEqual(kivrenza.run_arrow(CLAIM,[batch]),EXPECTED)

    @unittest.skipUnless(importlib.util.find_spec("duckdb"),"DuckDB optional")
    def test_duckdb(self):
        import duckdb
        db=duckdb.connect()
        self.addCleanup(db.close)
        db.execute("CREATE TEMP TABLE visits(year INT, days DECIMAL(12,4))")
        db.executemany("INSERT INTO visits VALUES (?,?)",ROWS)
        self.assertEqual(kivrenza.run_duckdb(CLAIM,db,"visits",batch_size=2),EXPECTED)

    @unittest.skipUnless(importlib.util.find_spec("pyarrow"),"Arrow optional")
    def test_arrow_and_parquet(self):
        import pyarrow as pa
        import pyarrow.parquet as pq
        table=pa.table({"days":[r[1] for r in ROWS],"year":[r[0] for r in ROWS]})
        self.assertEqual(kivrenza.run_arrow(CLAIM,table,batch_size=2),EXPECTED)
        self.assertEqual(kivrenza.run_arrow(CLAIM,table.to_reader()),EXPECTED)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"input.parquet"
            pq.write_table(table,path,row_group_size=2)
            self.assertEqual(kivrenza.run_parquet(CLAIM,path,batch_size=1),EXPECTED)
            src=CLAIM.replace("appointments.csv",path.name)
            self.assertEqual(kivrenza.run_text(src,base_dir=tmp),kivrenza.run_rows(src,ROWS))

    @unittest.skipUnless(os.environ.get("KIVRENZA_TEST_DSN"),"PostgreSQL test DSN optional")
    def test_postgres(self):
        import psycopg
        with psycopg.connect(os.environ["KIVRENZA_TEST_DSN"]) as db:
            db.execute("CREATE TEMP TABLE kvz_visits(year INT, days NUMERIC)")
            with db.cursor() as cur:
                cur.executemany("INSERT INTO kvz_visits VALUES (%s,%s)",ROWS)
            self.assertEqual(kivrenza.run_postgres(CLAIM,db,"kvz_visits",batch_size=2),EXPECTED)
            db.rollback()
