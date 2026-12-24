"""Bounded, restartable CSV ingestion for trusted local apps."""
import csv
from hashlib import sha256
from io import StringIO
from itertools import islice
import json
import re

from ..shield.validation import integer
from .storage import ConflictError, MAX_SAFE, _encode, _name, _session

MAX_FILE = 2 * 1024 * 1024
MAX_RECORDS = 50000
TYPES = ("text", "int", "uint", "money")
APP_ID = 0x534C5444
SCHEMA = (
    "CREATE TABLE datasets (dataset TEXT PRIMARY KEY, spec TEXT NOT NULL)",
    """CREATE TABLE imports (
        import_id TEXT PRIMARY KEY, dataset TEXT NOT NULL, total INTEGER NOT NULL,
        processed INTEGER NOT NULL DEFAULT 0, inserted INTEGER NOT NULL DEFAULT 0,
        duplicates INTEGER NOT NULL DEFAULT 0, rejected INTEGER NOT NULL DEFAULT 0
    )""",
    """CREATE TABLE records (
        seq INTEGER PRIMARY KEY, dataset TEXT NOT NULL, item TEXT NOT NULL,
        body TEXT NOT NULL, UNIQUE(dataset, item)
    )""",
    "CREATE INDEX by_dataset ON records(dataset, seq)",
    """CREATE TABLE issues (
        import_id TEXT NOT NULL, record INTEGER NOT NULL, code TEXT NOT NULL,
        field TEXT, PRIMARY KEY(import_id, record)
    )""",
)


def _definition(dataset, key, schema):
    _name(dataset)
    _name(key)
    if type(schema) is not dict or not 1 <= len(schema) <= 64:
        raise ValueError("Provide between 1 and 64 columns.")
    for name, kind in schema.items():
        if _name(name) != name.strip() or kind not in TYPES:
            raise ValueError("Use named columns of type text, int, uint or money.")
    if schema.get(key) != "text":
        raise ValueError("Choose a text column for the unique key.")
    return _encode({"csv_version": 1, "key": key, "schema": schema})


def _reader(text):
    try:
        yield from csv.reader(StringIO(text, newline=""), strict=True)
    except csv.Error as exc:
        raise ValueError("Invalid CSV quoting or field size.") from exc


def _inspect(text, schema):
    if type(text) is not str or len(text) > MAX_FILE or "\x00" in text:
        raise ValueError("Expected UTF-8 CSV text without NUL characters.")
    if len(text.encode("utf-8")) > MAX_FILE:
        raise ValueError("CSV exceeds 2 MiB.")
    # Windows checkouts and text readers can use different newline conventions.
    # Parse and fingerprint the same canonical text, including quoted cells.
    text = text.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    reader = _reader(text)
    header = [s.strip() for s in next(reader, [])]
    if len(header) != len(schema) or set(header) != set(schema):
        raise ValueError("CSV header must match the schema exactly, without duplicates.")
    # Complete structural validation before the first commit. Only one row is retained.
    total = 0
    for total, _ in enumerate(reader, 1):
        if total > MAX_RECORDS:
            raise ValueError("CSV exceeds 50,000 data records.")
    if not total:
        raise ValueError("No data records found.")
    return header, text, total


def _value(value, kind):
    value = value.strip()
    if not value:
        raise ValueError("required")
    if kind == "text":
        return value
    if kind == "money":
        # Preserve exact nonnegative decimal values across Python and JavaScript.
        if not re.fullmatch(r"[0-9]{1,15}(?:\.[0-9]{1,2})?", value):
            raise ValueError("invalid_money")
        whole, _, fraction = value.partition(".")
        return str(int(whole)) + "." + fraction.ljust(2, "0")
    if not re.fullmatch(r"-?[0-9]{1,16}", value):
        raise ValueError("invalid_" + kind)
    number = int(value)
    if abs(number) > MAX_SAFE or (kind == "uint" and number < 0):
        raise ValueError("invalid_" + kind)
    return number


def _insert(db, dataset, key, schema, header, row):
    if len(row) != len(header):
        return "wrong_column_count", None
    values = {}
    for name, cell in zip(header, row):
        try:
            values[name] = _value(cell, schema[name])
        except ValueError as exc:
            return str(exc), name
    if len(values[key].encode()) > 160:
        return "key_too_long", key
    try:
        encoded = _encode(values)
    except ValueError:
        return "record_too_large", None
    prior = db.execute("SELECT body FROM records WHERE dataset=? AND item=?",
                       (dataset, values[key])).fetchone()
    if prior:
        if prior[0] == encoded:
            return "duplicate", None
        return "key_conflict", key
    db.execute("INSERT INTO records(dataset,item,body) VALUES(?,?,?)",
               (dataset, values[key], encoded))
    return "inserted", None


def _report(db, import_id):
    result = db.execute("SELECT * FROM imports WHERE import_id=?", (import_id,)).fetchone()
    if not result:
        return None
    report = dict(result)
    report["complete"] = report["processed"] == report["total"]
    return report


class Data:
    """A dataset has a fixed schema and immutable rows keyed by a text field."""

    def __init__(self, path):
        self._path = path

    def _db(self, write=False):
        return _session(self._path, write=write, application=APP_ID, schema=SCHEMA)

    def import_csv(self, dataset, text, *, key, schema, batch_size=100, max_batches=None):
        """Commit rows, errors and progress together. Replay with identical input to resume."""
        integer("batch_size", batch_size, high=1000)
        if max_batches is not None:
            integer("max_batches", max_batches, high=MAX_RECORDS)
        spec = _definition(dataset, key, schema)
        schema = schema.copy()
        header, text, total = _inspect(text, schema)
        digest = sha256(_encode([dataset, spec]).encode())
        digest.update(text.encode("utf-8"))
        import_id = digest.hexdigest()
        reader = _reader(text)
        next(reader)
        cursor = new = batches = 0
        while True:
            with self._db(write=True) as db:
                if batches == 0:
                    db.execute("INSERT OR IGNORE INTO datasets VALUES(?,?)", (dataset, spec))
                    stored = db.execute("SELECT spec FROM datasets WHERE dataset=?", (dataset,))
                    if stored.fetchone()[0] != spec:
                        raise ConflictError("Choose a new dataset or use the existing schema.")
                    db.execute("INSERT OR IGNORE INTO imports(import_id,dataset,total) "
                               "VALUES(?,?,?)", (import_id, dataset, total))
                # Read the checkpoint under the write lock in case a peer advanced it.
                report = _report(db, import_id)
                if report["complete"]:
                    break
                for _ in range(report["processed"] - cursor):
                    next(reader)
                cursor = report["processed"]
                inserted = duplicate = rejected = 0
                for row in islice(reader, batch_size):
                    cursor += 1
                    code, field = _insert(db, dataset, key, schema, header, row)
                    if code == "inserted":
                        inserted += 1
                    elif code == "duplicate":
                        duplicate += 1
                    else:
                        db.execute("INSERT INTO issues VALUES(?,?,?,?)",
                                   (import_id, cursor, code, field))
                        rejected += 1
                db.execute("UPDATE imports SET processed=?, inserted=inserted+?, "
                           "duplicates=duplicates+?, rejected=rejected+? WHERE import_id=?",
                           (cursor, inserted, duplicate, rejected, import_id))
                report = _report(db, import_id)
            new += inserted + duplicate + rejected
            batches += 1
            if report["complete"] or batches == max_batches:
                break
        return dict(report, newly_processed=new, batches=batches)

    def status(self, import_id):
        _name(import_id)
        with self._db() as db:
            return _report(db, import_id)

    def rows(self, dataset, *, after=0, limit=25):
        """Use the last returned sequence as the next exclusive cursor."""
        _name(dataset)
        integer("after", after, low=0, high=MAX_SAFE)
        integer("limit", limit, high=50)
        with self._db() as db:
            records = db.execute("SELECT seq,body FROM records WHERE dataset=? AND seq>? "
                                 "ORDER BY seq LIMIT ?", (dataset, after, limit))
            return [{"sequence": r[0], "values": json.loads(r[1])} for r in records]

    def issues(self, import_id, *, after=0, limit=25):
        """One error per rejected data record. Record 1 follows the header."""
        _name(import_id)
        integer("after", after, low=0, high=MAX_SAFE)
        integer("limit", limit, high=50)
        with self._db() as db:
            errors = db.execute("SELECT record,code,field FROM issues WHERE import_id=? "
                                "AND record>? ORDER BY record LIMIT ?", (import_id, after, limit))
            return [dict(r) for r in errors]

    @staticmethod
    def _columns(db, dataset):
        row = db.execute("SELECT spec FROM datasets WHERE dataset=?", (_name(dataset),)).fetchone()
        if not row:
            raise ValueError("Unknown dataset.")
        return json.loads(row[0])["schema"]

    def analyze(self, dataset, column, *, group_by=None):
        """Scan once using integer arithmetic, returning exact totals as strings."""
        from decimal import Decimal, localcontext

        _name(column)
        if group_by is not None:
            _name(group_by)
        groups = {}
        with self._db() as db:
            schema = self._columns(db, dataset)
            if schema.get(column) not in ("int", "uint", "money"):
                raise ValueError("Choose a numeric column.")
            if group_by is not None and group_by not in schema:
                raise ValueError("Unknown grouping column.")
            money = schema[column] == "money"
            for body, in db.execute("SELECT body FROM records WHERE dataset=?", (dataset,)):
                row = json.loads(body)
                key = row[group_by] if group_by is not None else None
                if key not in groups and len(groups) >= 200:
                    raise ValueError("Choose a field with at most 200 groups.")
                if isinstance(key, str) and len(key.encode()) > 256:
                    raise ValueError("Group names must fit 256 bytes.")
                value = int(row[column].replace(".", "")) if money else row[column]
                stats = groups.setdefault(key, [0, 0, value, value])
                stats[0] += 1
                stats[1] += value
                stats[2] = min(stats[2], value)
                stats[3] = max(stats[3], value)

        def display(n):
            return f"{n // 100}.{n % 100:02d}" if money else str(n)

        results = []
        with localcontext() as ctx:
            ctx.prec = 48
            for key in sorted(groups):
                count, total, low, high = groups[key]
                mean = Decimal(total) / (count * (100 if money else 1))
                results.append(dict(group=key, count=count, total=display(total),
                                    minimum=display(low), maximum=display(high),
                                    mean=format(mean, ".4f")))
        return dict(dataset=dataset, column=column, group_by=group_by, groups=results)

    def top(self, dataset, column, *, limit=10, descending=True):
        """Bounded top-k over one consistent snapshot, with earlier rows winning ties."""
        import heapq

        _name(column)
        integer("limit", limit, high=50)
        if type(descending) is not bool:
            raise ValueError("descending must be boolean.")
        with self._db() as db:
            kind = self._columns(db, dataset).get(column)
            if kind is None:
                raise ValueError("Unknown sort field.")

            def rows():
                for seq, body in db.execute("SELECT seq,body FROM records WHERE dataset=? "
                                            "ORDER BY seq", (dataset,)):
                    yield dict(sequence=seq, values=json.loads(body))

            def sort_key(row):
                value = row["values"][column]
                if kind == "money":
                    return int(value.replace(".", ""))
                return value.casefold() if kind == "text" else value

            select = heapq.nlargest if descending else heapq.nsmallest
            return select(limit, rows(), key=sort_key)
