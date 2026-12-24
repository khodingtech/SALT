"""Small product-local cache. Application values cannot impersonate computed reports."""
import json
import time

from ..shield.validation import integer
from .storage import _name, _encode

ENTRY_LIMIT = 128
BYTE_LIMIT = 2 * 1024 * 1024
REPORT_LIMIT = 256 * 1024
DDL = """CREATE TABLE IF NOT EXISTS salt_cache (
    seq INTEGER PRIMARY KEY, area TEXT NOT NULL, key TEXT NOT NULL,
    value TEXT NOT NULL, size INTEGER NOT NULL, expires REAL NOT NULL,
    UNIQUE(area,key))"""


def _exists(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='salt_cache'").fetchone()


def _read(db, area, key):
    if not _exists(db):
        return {"hit": False}
    row = db.execute("SELECT value FROM salt_cache WHERE area=? AND key=? AND expires>?",
                     (area, key, time.time())).fetchone()
    return {"hit": False} if row is None else dict(hit=True, value=json.loads(row[0]))


def _write(db, area, key, raw, ttl):
    size = len(raw.encode())
    if size > REPORT_LIMIT:
        return False
    now = time.time()
    db.execute(DDL)
    db.execute("DELETE FROM salt_cache WHERE expires<=?", (now,))
    db.execute("INSERT OR REPLACE INTO salt_cache(area,key,value,size,expires) VALUES(?,?,?,?,?)",
               (area, key, raw, size, now + ttl))
    # Evict oldest writes first without loading the values or writing on reads.
    total = 0
    for rank, (seq, length) in enumerate(db.execute(
            "SELECT seq,size FROM salt_cache WHERE area=? ORDER BY seq DESC", (area,)), 1):
        total += length
        if rank > ENTRY_LIMIT or total > BYTE_LIMIT:
            db.execute("DELETE FROM salt_cache WHERE area=? AND seq<=?", (area, seq))
            break
    return True


def _stats(db):
    stats = dict(entries=0, reports=0, payload_bytes=0)
    if _exists(db):
        for area, count, size in db.execute(
                "SELECT area,count(*),sum(size) FROM salt_cache WHERE expires>? GROUP BY area",
                (time.time(),)):
            stats["reports" if area == "report" else "entries"] = count
            stats["payload_bytes"] += size
    return stats


class Cache:
    """Expiring JSON values. Use State for data that must survive eviction."""

    def __init__(self, data):
        self._data = data

    def put(self, key, value, *, ttl=300):
        _name(key)
        integer("ttl", ttl, high=86400)
        raw = _encode(value)
        with self._data._db(write=True) as db:
            return _write(db, "app", key, raw, ttl)

    def get(self, key):
        _name(key)
        with self._data._db() as db:
            return _read(db, "app", key)

    def delete(self, key):
        _name(key)
        with self._data._db(write=True) as db:
            return bool(_exists(db) and db.execute(
                "DELETE FROM salt_cache WHERE area='app' AND key=?", (key,)).rowcount)

    def clear(self, *, area="app"):
        if area not in ("app", "report"):
            raise ValueError("Choose app or report.")
        with self._data._db(write=True) as db:
            if not _exists(db):
                return 0
            return db.execute("DELETE FROM salt_cache WHERE area=?", (area,)).rowcount

    def stats(self):
        with self._data._db() as db:
            return _stats(db)
