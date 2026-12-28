"""Batch adapters for Kivrenza claims and questions. Optional drivers load on demand."""
from contextlib import closing
from decimal import Decimal
import math
import re
from uuid import uuid4


def columns(program):
    from kvz_frontend import parse_source
    return parse_source(program).columns()


def _size(n):
    if type(n) is not int or n < 1:
        raise ValueError("batch_size must be a positive integer")
    return n


def _decimal(x):
    if isinstance(x, float):
        if not math.isfinite(x):
            raise ValueError("Non-finite measurement")
        x = Decimal(str(x))
    return format(x, "f") if isinstance(x, Decimal) else x


def _batches(batches, group, field, *dimensions):
    for batch in batches:
        indices = [batch.schema.get_field_index(c) for c in (group, field, *dimensions)]
        if min(indices) < 0:
            raise ValueError(f"Expected unique Arrow columns {group}, {field}")
        vectors = [batch.column(i).to_pylist() for i in indices]
        for key, x, *labels in zip(*vectors, strict=True):
            yield key, _decimal(x), *labels


def run_arrow(program, data, *, batch_size=65536):
    """Read a PyArrow Table, RecordBatch, RecordBatchReader or iterable of batches."""
    from kivrenza import run_rows
    group, field, *dimensions = columns(program)
    _size(batch_size)
    if hasattr(data, "to_batches"):
        data = data.select([group, field, *dimensions]).to_batches(max_chunksize=batch_size)
    elif hasattr(data, "column"):
        data = [data]
    return run_rows(program, _batches(data, group, field, *dimensions))


def parquet_rows(path, group, field, batch_size=65536, dimensions=()):
    try:
        import pyarrow.parquet as pq
    except ImportError as exc:
        raise ValueError("Parquet input needs pyarrow. Install the arrow extra.") from exc
    with open(path, "rb") as stream:
        parquet = pq.ParquetFile(stream)
        yield from _batches(parquet.iter_batches(batch_size=_size(batch_size),
                                                columns=[group, field, *dimensions]), group, field, *dimensions)


def run_parquet(program, path, *, batch_size=65536):
    from kivrenza import run_rows
    group, field, *dimensions = columns(program)
    return run_rows(program, parquet_rows(path, group, field, batch_size, dimensions))


def _identifier(name):
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", name):
        raise ValueError("Expected a simple SQL identifier")
    return '"' + name + '"'


def _statement(program, table, schema):
    projection = ", ".join(map(_identifier, columns(program)))
    target = _identifier(table)
    if schema is not None:
        target = _identifier(schema) + "." + target
    return f"SELECT {projection} FROM {target}"


def _read(program, cursor, size):
    from kivrenza import run_rows
    def rows():
        while True:
            batch = cursor.fetchmany(size)
            if not batch:
                break
            for key, x, *labels in batch:
                yield key, _decimal(x), *labels
    return run_rows(program, rows())


def run_duckdb(program, connection, table, *, schema=None, batch_size=65536):
    """Use the supplied connection, including its temporary tables."""
    sql = _statement(program, table, schema)
    _size(batch_size)
    return _read(program, connection.execute(sql), batch_size)


def run_postgres(program, connection, table, *, schema=None, batch_size=65536):
    """Use a server-side Psycopg cursor in the caller's transaction."""
    sql = _statement(program, table, schema)
    _size(batch_size)
    if connection.autocommit:
        raise ValueError("PostgreSQL requires a non-autocommit transaction")
    with closing(connection.cursor(name="kvz_" + uuid4().hex)) as cursor:
        cursor.execute(sql)
        return _read(program, cursor, batch_size)
