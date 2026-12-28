"""Shared spill threshold for exact uniqueness checks within one analysis."""
from contextvars import ContextVar
from contextlib import contextmanager
import sqlite3
from kvz_performance import observe_index
import sys

budget = ContextVar("index_mib", default=16)


@contextmanager
def index_budget(mib):
    if type(mib) is not int or mib < 0:
        raise ValueError("index budget must be a nonnegative integer in MiB")
    token = budget.set(mib)
    try:
        yield
    finally:
        budget.reset(token)


class Indexes(dict):
    def __init__(self, resources):
        super().__init__()
        self.resources = resources
        self.limit = budget.get() * 2**20
        self.payload = 0
        self.db = None

    def __missing__(self, field):
        self[field] = column = Column(self, len(self))
        return column

    def spill(self):
        # Empty filename creates a private temporary DB deleted on close.
        db = self.db = sqlite3.connect("")
        self.resources.callback(db.close)
        self.resources.callback(observe_index, db)
        db.execute("PRAGMA cache_size=-2048")
        db.execute("CREATE TABLE counts (c INTEGER, k TEXT, n INTEGER, PRIMARY KEY(c,k)) WITHOUT ROWID")
        db.execute("BEGIN")
        for column in self.values():
            db.executemany("INSERT INTO counts VALUES (?,?,?)",
                           ((column.number, key, n) for key, n in column.data.items()))
            column.data.clear()


class Column:
    def __init__(self, owner, number):
        self.owner = owner
        self.number = number
        self.data = {}

    def add(self, key):
        pool = self.owner
        if pool.db is None:
            if key in self.data:
                self.data[key] += 1
                return
            pool.payload += sys.getsizeof(key) + sys.getsizeof(1)
            self.data[key] = 1
            if pool.payload + sum(sys.getsizeof(c.data) for c in pool.values()) > pool.limit:
                pool.spill()
            return
        pool.db.execute("INSERT INTO counts VALUES (?,?,1) "
                        "ON CONFLICT(c,k) DO UPDATE SET n=n+1", (self.number, key))

    def __getitem__(self, key):
        if self.owner.db is None:
            return self.data.get(key, 0)
        result = self.owner.db.execute("SELECT n FROM counts WHERE c=? AND k=?",
                                       (self.number, key)).fetchone()
        return result[0] if result else 0
