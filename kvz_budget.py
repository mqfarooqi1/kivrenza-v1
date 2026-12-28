"""Deterministic logical-work ledger for explicitly supported executions."""
from contextlib import contextmanager
from contextvars import ContextVar

_current = ContextVar("kivrenza_work_meter", default=None)


class WorkLimit(Exception):
    def __init__(self, kind, requested):
        self.kind, self.requested = kind, requested
        super().__init__("logical work budget exhausted")


class Meter:
    def __init__(self, limit):
        if type(limit) is not int or limit < 0:
            raise ValueError("max_work must be a nonnegative integer")
        self.limit, self.used, self.by_kind = limit, 0, {}

    def charge(self, kind, count=1):
        if type(count) is not int or count < 0:
            raise ValueError("work charge must be a nonnegative integer")
        if not count:
            return
        if count > self.limit - self.used:
            raise WorkLimit(kind, count)
        self.used += count
        self.by_kind[kind] = self.by_kind.get(kind, 0) + count

    def snapshot(self):
        return dict(limit=self.limit, used=self.used, by_kind=dict(self.by_kind))


def current_meter():
    return _current.get()


def charge(kind, count=1):
    meter = current_meter()
    if meter is not None:
        meter.charge(kind, count)


@contextmanager
def metered(limit):
    meter = Meter(limit) if limit is not None else None
    token = _current.set(meter)
    try:
        yield meter
    finally:
        _current.reset(token)
