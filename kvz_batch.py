"""Bounded vector reductions. No group state changes until the batch is safe."""
import re
from kvz_performance import observe_batch

LIMIT = 8192
MINIMUM = 1024
MAX_CHARS = 262144
INTEGER = re.compile(r"[+-]?[0-9]{1,19}")
CENTS = re.compile(r"[+-]?[0-9]{1,17}\.[0-9]{2}")
MAX_INT = 2**63 - 1


def _numpy():
    try:
        import numpy
    except ImportError:
        return None
    return numpy


def costs(rows, groups, width):
    """Relative work units, not a wall-clock prediction."""
    scalar = rows * (2 + 2 * width)
    vector = 1024 + rows * (1 + width) + groups * (4 + 4 * width)
    return scalar, vector


def reduce_batch(batch, group, fields):
    if len(batch) < MINIMUM:
        return None, "small"
    positions, first, codes = {}, [], []
    for index, row in batch:
        label = row[group]
        if not label.strip():
            return None, "format"
        if label not in positions:
            positions[label] = len(first)
            first.append(index)
        codes.append(positions[label])
    scalar, vector = costs(len(batch), len(first), len(fields))
    if vector >= scalar:
        return None, "many_groups"
    bound = MAX_INT // len(batch)
    prepared = []
    for field in fields:
        factor = 100 if "." in batch[0][1][field] else 1
        valid = CENTS.fullmatch if factor == 100 else INTEGER.fullmatch
        values = []
        for _, row in batch:
            token = row[field]
            if not valid(token):
                return None, "format"
            value = int(token.replace(".", "")) if factor == 100 else int(token)
            if abs(value) > bound:
                return None, "range"
            values.append(value)
        prepared.append((values, factor))
    np = _numpy()
    if np is None:
        return None, "no_numpy"
    codes = np.asarray(codes, dtype=np.intp)
    counts = np.bincount(codes).tolist()
    results = []
    for values, factor in prepared:
        totals = np.zeros(len(first), dtype=np.int64)
        np.add.at(totals, codes, np.asarray(values, dtype=np.int64))
        results.append([(v, factor) for v in totals.tolist()])
    return zip(positions, first, counts, zip(*results)), "vector"


def batches(reader, width):
    batch, size = [], 0
    for index, fields in enumerate(reader, 1):
        length = sum(map(len, fields))
        if batch and (size + length > MAX_CHARS or len(fields) != width):
            yield batch
            batch, size = [], 0
        if len(fields) != width or length > MAX_CHARS:
            yield [(index, fields)]
            continue
        batch.append((index, fields))
        size += length
        if len(batch) == LIMIT:
            yield batch
            batch, size = [], 0
    if batch:
        yield batch


def dispatch(reader, columns, key, measures, merge, take):
    group = columns.index(key)
    fields = [columns.index(name) for name in measures]
    for batch in batches(reader, len(columns)):
        if len(batch[0][1]) != len(columns):
            yield from batch
            continue
        result, reason = reduce_batch(batch, group, fields)
        observe_batch(reason, len(batch), len(fields))
        if result is None:
            yield from batch
        else:
            for label, first, count, totals in result:
                merge(label, first, count, totals)
            take["after"] += len(batch)
