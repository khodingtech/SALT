"""Explicit local data sources. File paths and SQL stay in trusted Python code."""
from contextlib import closing
import csv
from decimal import Decimal
from io import StringIO
import math
from pathlib import Path
import sqlite3

from .data import MAX_FILE, MAX_RECORDS, _definition
from ..shield.validation import integer


def _cell(value):
    if value is None:
        return ""
    if type(value) is float and not math.isfinite(value):
        raise ValueError("Replace non-finite values before importing.")
    if type(value) not in (int, str, float, Decimal):
        raise ValueError("Use text, integer, decimal or null cells.")
    if isinstance(value, Decimal) and (not value.is_finite() or abs(value.as_tuple().exponent) > 256):
        raise ValueError("Invalid decimal value.")
    text = format(value, "f") if isinstance(value, Decimal) else str(value)
    if len(text) > 65536:
        raise ValueError("Cell too large.")
    return text


def records(data, dataset, rows, *, schema, key, batch_size=100, atomic=False):
    """Validate shape and source size before using the existing resumable CSV path."""
    _definition(dataset, key, schema)
    header = list(schema)
    buffer = StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(header)
    size = len(buffer.getvalue().encode())
    for i, record in enumerate(rows, 1):
        if i > MAX_RECORDS or type(record) is not dict or record.keys() != schema.keys():
            raise ValueError("Use up to 50,000 records matching the schema.")
        start = buffer.tell()
        writer.writerow([_cell(record[column]) for column in header])
        buffer.seek(start)
        size += len(buffer.read().encode())
        if size > MAX_FILE:
            raise ValueError("Converted input exceeds 2 MiB.")
    return data.import_csv(dataset, buffer.getvalue(), schema=schema, key=key,
                           batch_size=batch_size, atomic=atomic)


def _authorize(action, arg1, arg2, database, trigger):
    if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ):
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_FUNCTION and arg2 in {
        "sum", "count", "avg", "min", "max", "round", "coalesce", "lower", "upper", "trim"
    }:
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def sqlite_source(data, dataset, path, query, *, schema, key, params=(), batch_size=100):
    _definition(dataset, key, schema)
    if type(query) is not str or not 1 <= len(query.encode()) <= 16384:
        raise ValueError("Supply a bounded SELECT query.")
    source = Path(path).resolve(strict=True)
    if not source.is_file() or (data._path.exists() and source.samefile(data._path)):
        raise ValueError("Choose an external SQLite file.")
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        db.set_authorizer(_authorize)
        budget = iter(range(5000))
        db.set_progress_handler(lambda: int(next(budget, None) is None), 1000)
        cursor = db.execute(query, params)
        names = [c[0] for c in cursor.description or ()]
        if len(names) != len(schema) or set(names) != set(schema):
            raise ValueError("SELECT unique column names matching the schema.")
        return records(data, dataset, (dict(zip(names, row)) for row in cursor),
                       schema=schema, key=key, batch_size=batch_size)


def _pandas():
    try:
        import pandas
    except ImportError as error:
        raise ImportError("Pandas is optional. Use import_records or import_sqlite without it.") from error
    return pandas


def frame_source(data, dataset, frame, *, schema, key, batch_size=100):
    pd = _pandas()
    _definition(dataset, key, schema)
    if (not isinstance(frame, pd.DataFrame) or not frame.columns.is_unique or
            set(frame.columns) != set(schema) or len(frame) > MAX_RECORDS):
        raise ValueError("Use a DataFrame with unique columns matching the schema.")
    def rows():
        for row in frame.itertuples(index=False, name=None):
            values = {}
            for name, value in zip(frame.columns, row):
                if not pd.api.types.is_scalar(value):
                    raise ValueError("Only scalar cells are supported.")
                if pd.isna(value):
                    value = None
                elif hasattr(value, "item"):
                    value = value.item()
                values[name] = value
            yield values
    return records(data, dataset, rows(), schema=schema, key=key, batch_size=batch_size)


def frames(data, dataset, *, page_size=50):
    integer("page_size", page_size, high=50)
    pd = _pandas()
    after = 0
    while True:
        page = data.rows(dataset, after=after, limit=page_size)
        if not page:
            return
        after = page[-1]["sequence"]
        yield pd.DataFrame.from_records([r["values"] for r in page])
