"""Bounded one-pass analysis and duplicate-aware embedding batches."""
from decimal import Decimal, Context, localcontext
from hashlib import sha256
import json
import sqlite3

from . import cache
from .storage import _name
from .rag import Knowledge, _check


def _revision(db, dataset):
    # SALT Data has immutable, insert-only rows. Cache and records live in the
    # same database, so a snapshot or restore carries its matching revision.
    return db.execute("SELECT coalesce(max(seq),0) FROM records WHERE dataset=?",
                      (dataset,)).fetchone()[0]


def _format(groups, index, money):
    def display(n):
        return f"{n // 100}.{n % 100:02d}" if money else str(n)

    result = []
    with localcontext(Context(prec=48)):
        for key in sorted(groups):
            count, total, low, high = groups[key][index]
            mean = Decimal(total) / (count * (100 if money else 1))
            result.append(dict(group=key, count=count, total=display(total),
                               minimum=display(low), maximum=display(high), mean=format(mean, ".4f")))
    return result


def _scan(db, dataset, fields, group_by):
    groups = {}
    rows = 0
    for body, in db.execute("SELECT body FROM records WHERE dataset=?", (dataset,)):
        row = json.loads(body)
        group = row[group_by] if group_by is not None else None
        if group not in groups:
            if len(groups) >= 200:
                raise ValueError("Choose a field with at most 200 groups.")
            if isinstance(group, str) and len(group.encode()) > 256:
                raise ValueError("Group names must fit 256 bytes.")
            groups[group] = [[0, 0, None, None] for _ in fields]
        for (name, money), stats in zip(fields, groups[group]):
            # A count-only question needs no numeric column in the source.
            value = 1 if name is None else row[name]
            if money:
                value = int(value.replace(".", ""))
            stats[0] += 1
            stats[1] += value
            if stats[2] is None or value < stats[2]:
                stats[2] = value
            if stats[3] is None or value > stats[3]:
                stats[3] = value
        rows += 1
    results = [dict(dataset=dataset, column=name, group_by=group_by,
                    groups=_format(groups, i, money)) for i, (name, money) in enumerate(fields)]
    return dict(rows=rows, results=results)


class Compute:
    def __init__(self, data):
        self._data = data

    def summarize(self, dataset, columns, *, group_by=None, use_cache=False):
        """Read one committed snapshot. Cache writes are optional and best effort."""
        _name(dataset)
        if type(columns) is not list or not 1 <= len(columns) <= 8:
            raise ValueError("Supply 1 to 8 numeric column names.")
        names = [_name(c) for c in columns]
        if len(set(names)) != len(names) or type(use_cache) is not bool:
            raise ValueError("Choose distinct columns and a boolean use_cache.")
        if group_by is not None:
            _name(group_by)
        status = "off"
        with self._data._db() as db:
            schema = self._data._columns(db, dataset)
            if any(schema.get(c) not in ("int", "uint", "money") for c in names):
                raise ValueError("Choose numeric columns.")
            if group_by is not None and group_by not in schema:
                raise ValueError("Unknown grouping column.")
            if use_cache:
                revision = _revision(db, dataset)
                token = json.dumps(["summary-v1", dataset, names, group_by, revision])
                key = sha256(token.encode()).hexdigest()
                saved = cache._read(db, "report", key)
                if saved["hit"]:
                    return dict(**saved["value"], cache="hit", rows_scanned=0)
            fields = [(name, schema[name] == "money") for name in names]
            result = _scan(db, dataset, fields, group_by)
        if use_cache:
            status = "skipped"
            raw = json.dumps(result, ensure_ascii=False, separators=(",", ":"))
            if len(raw.encode()) <= cache.REPORT_LIMIT:
                try:
                    with self._data._db(write=True) as db:
                        if _revision(db, dataset) == revision:
                            cache._write(db, "report", key, raw, 600)
                            status = "stored"
                except sqlite3.OperationalError:
                    # A busy or read-only cache must not discard a completed analysis.
                    pass
        return dict(**result, cache=status, rows_scanned=result["rows"])

    @staticmethod
    def embed_many(texts):
        """Encode unique inputs once. Positions restore input order without copying vectors."""
        if type(texts) is not list or not 1 <= len(texts) <= 128:
            raise ValueError("Supply 1 to 128 texts.")
        size = 0
        unique = {}
        positions = []
        for text in texts:
            _check(text, 8192)
            size += len(text.encode())
            if size > 65536:
                raise ValueError("Combined input exceeds 64 KiB.")
            positions.append(unique.setdefault(text, len(unique)))
        return dict(vectors=[Knowledge.embed(text) for text in unique], positions=positions)
