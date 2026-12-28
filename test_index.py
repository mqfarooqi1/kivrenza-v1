import sqlite3
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from kvz_index import Indexes, budget, index_budget
from kvz_pipeline import analyse


class IndexTests(unittest.TestCase):
    def test_switch_preserves_two_columns(self):
        with ExitStack() as stack:
            indexes = Indexes(stack)
            a, b = indexes["a"], indexes["b"]
            for value in ("001", "1", "A", "a", "\u00e9", "e\u0301", "x\x00y"):
                a.add(value)
            b.add("1")
            a.add("001")
            self.assertIsNone(indexes.db)
            indexes.limit = 0
            b.add("001")
            a.add("001")
            self.assertEqual((a["001"], b["001"], b["1"]), (3, 1, 1))
            for value in ("1", "A", "a", "\u00e9", "e\u0301", "x\x00y"):
                self.assertEqual(a[value], 1)
            self.assertFalse(a.data)
        with self.assertRaises(sqlite3.ProgrammingError):
            indexes.db.execute("select 1")

    def test_equivalence(self):
        for name in ("impact.kvz", "typed.kvz"):
            source = Path(name).read_text()
            expected = analyse(source, Path("."))
            with index_budget(0):
                self.assertEqual(analyse(source, Path(".")), expected)

    def test_error_and_reset(self):
        with self.assertRaisesRegex(ValueError, "temporary uniqueness index"):
            with index_budget(0), patch("sqlite3.connect", side_effect=sqlite3.OperationalError("disk full")):
                analyse(Path("impact.kvz").read_text(), Path("."))
        self.assertEqual(budget.get(), 16)
        with self.assertRaises(ValueError):
            with index_budget(-1):
                pass

    def test_no_unique_no_disk(self):
        with index_budget(0), patch("sqlite3.connect", side_effect=AssertionError):
            analyse(Path("typed.kvz").read_text().replace("is unique", "present"), Path("."))
