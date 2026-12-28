"""Optional stage observations kept separate from reproducible reports."""
from contextlib import contextmanager
from contextvars import ContextVar
import sys
from time import perf_counter

_current = ContextVar("performance", default=None)


def peak_bytes():
    """OS high-water mark of this process, including Python startup."""
    if sys.platform == "win32":
        import ctypes as c
        class Counters(c.Structure):
            _fields_ = [("size", c.c_uint32), ("faults", c.c_uint32),
                        ("peak", c.c_size_t), ("rest", c.c_size_t * 7)]
        info = Counters()
        info.size = c.sizeof(info)
        if c.windll.psapi.GetProcessMemoryInfo(c.c_void_p(-1),
                                               c.byref(info), info.size):
            return info.peak
    elif sys.platform.startswith("linux") or sys.platform == "darwin":
        import resource
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if sys.platform == "darwin" else 1024)
    return None


@contextmanager
def stage(name):
    state = _current.get()
    if state is None:
        yield
        return
    emit = state["emit"]
    emit(name + " started")
    start = perf_counter()
    try:
        yield
    finally:
        elapsed = perf_counter() - start
        times = state["times"]
        times[name] = times.get(name, 0) + elapsed
        emit(f"{name} ended after {elapsed:.4f} s")


def observe_index(db):
    state = _current.get()
    if state is not None:
        pages = db.execute("PRAGMA page_count").fetchone()[0]
        size = db.execute("PRAGMA page_size").fetchone()[0]
        state["sqlite"] = max(state["sqlite"], pages * size)


EXPLANATIONS = {
    "startup": "Small multi-column file. Avoid loading NumPy for this run.",
    "small": "Too few records to amortise batch setup.",
    "many_groups": "Estimated group merge cost removes the vector advantage.",
    "format": "A group is blank or a column needs general decimal parsing.",
    "range": "A partial sum could exceed the signed 64-bit range.",
    "no_numpy": "Optional NumPy backend unavailable.",
    "vector": "Estimated work favours shared grouping and all columns passed safety checks.",
}


def observe_batch(reason, rows, width):
    state = _current.get()
    if state is not None:
        info = state.setdefault("decisions", {}).setdefault(reason, dict(
            rows=0, measured_columns=width, explanation=EXPLANATIONS[reason]))
        info["rows"] += rows
        counts = state.setdefault("batches", {})
        counts[reason] = counts.get(reason, 0) + 1


def observe_rank_index(distinct, observations):
    """Count constructed rank indexes, not per-quantile queries or virtual inserts."""
    state = _current.get()
    if state is not None:
        info = state.setdefault("rank_index", dict(builds=0, distinct_values=0, observations=0))
        info["builds"] += 1
        info["distinct_values"] += distinct
        info["observations"] += observations


def profile(operation, emit=lambda message: None):
    state = dict(times={}, sqlite=0, emit=emit)
    token = _current.set(state)
    try:
        emit("execution started")
        start = perf_counter()
        report = operation()
        elapsed = perf_counter() - start
        emit(f"execution completed in {elapsed:.4f} s")
    finally:
        _current.reset(token)
    times = state["times"]
    times["other"] = max(0, elapsed - sum(times.values()))
    largest = max(times, key=times.get)
    tips = []
    if state["sqlite"]:
        tips.append("Temporary SQLite was used. Compare a higher --index-mib threshold if RAM permits.")
    table = report.get("pipeline", {})
    if "grouping" in times and any("source_rows" in r for r in table.get("rows", {}).values()):
        tips.append("If record numbers are unnecessary, try reveal totals to reduce output size.")
    if table.get("contract", {}).get("quarantined"):
        tips.append("Rejected records retain detailed findings. Inspect repeated failures before scaling up.")
    return dict(report=report, performance=dict(seconds=elapsed, stage_seconds=times,
                decisions=state.get("decisions", {}), batches=state.get("batches", {}),
                rank_index=state.get("rank_index", {"builds":0,"distinct_values":0,"observations":0}),
                largest_stage=largest, process_peak_bytes=peak_bytes(),
                sqlite_index_bytes=state["sqlite"], recommendations=tips))
