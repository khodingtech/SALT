"""Local SQLite storage. No background service or automatic network delivery."""
from contextlib import closing
from functools import lru_cache
import os
from pathlib import Path
import sqlite3
import tempfile
import uuid

from .journal import full_sync, wal_supported
from .schema import BASE, COMPACT, COMPACT_VERSION, MIGRATIONS, VERSION


class StoreError(RuntimeError):
    """Unsupported schema, missing state or failed integrity check."""


def _ddl(conn):
    return dict(conn.execute("SELECT name, sql FROM sqlite_master "
                             "WHERE name NOT GLOB 'sqlite_*' AND sql IS NOT NULL"))


@lru_cache(maxsize=3)
def _expected(version):
    with closing(sqlite3.connect(":memory:")) as model:
        if version == COMPACT_VERSION:
            for statement in COMPACT:
                model.execute(statement)
            return _ddl(model)
        for statement in BASE:
            model.execute(statement)
        for step in range(1, version + 1):
            for statement in MIGRATIONS[step]:
                model.execute(statement)
        return _ddl(model)


def _inspect(conn, *, allow_legacy=False):
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version not in (VERSION, COMPACT_VERSION) and not (allow_legacy and 0 <= version < VERSION):
        raise StoreError("unsupported database version")
    objects = _ddl(conn)
    expected = _expected(version)
    if not objects.items() <= expected.items() or (version and objects != expected):
        raise StoreError("unrecognized or incomplete SALT schema")
    return version, bool(objects)


def _verify(conn, *, allow_legacy=False):
    if conn.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise StoreError("SQLite integrity check failed")
    version, populated = _inspect(conn, allow_legacy=allow_legacy)
    if version == COMPACT_VERSION and conn.execute("PRAGMA foreign_key_check").fetchone():
        raise StoreError("orphaned event")
    return version, populated


def _open(path, mode="ro"):
    return sqlite3.connect(path.as_uri() + "?mode=" + mode, uri=True, timeout=30)


def _copy(source, destination, *, allow_legacy=False):
    """Publish only a verified database, without replacing an existing path."""
    destination = Path(destination).absolute()
    if any(os.path.lexists(str(destination) + suffix)
           for suffix in ("", "-wal", "-shm", "-journal")):
        raise FileExistsError(destination)
    with tempfile.TemporaryDirectory(dir=destination.parent) as folder:
        staged = Path(folder) / "snapshot.db"
        with closing(_open(source)) as reader, closing(sqlite3.connect(staged)) as writer:
            reader.backup(writer)
            if not _verify(writer, allow_legacy=allow_legacy)[1]:
                raise StoreError("empty database is not a SALT backup")
            writer.execute("PRAGMA journal_mode=DELETE")
        os.link(staged, destination)
    return destination


class Store:
    """Opening an existing v0.6 database explicitly opts it into migration."""
    def __init__(self, database, *, compact=False):
        self.path = Path(database).resolve()
        self.migration_backup = None
        with closing(_open(self.path, "rwc")) as conn, conn:
            full_sync(conn)
            conn.execute("BEGIN IMMEDIATE")
            version, populated = _inspect(conn, allow_legacy=True)
            self.version = version or VERSION
            if compact and version != COMPACT_VERSION:
                if populated:
                    raise StoreError("compact layout requires an empty database")
                for statement in COMPACT:
                    conn.execute(statement)
                conn.execute(f"PRAGMA user_version={COMPACT_VERSION}")
                self.version = _verify(conn)[0]
                return
            if version in (VERSION, COMPACT_VERSION):
                return
            if populated:
                target = self.path.with_name(f"{self.path.name}.pre-v{VERSION}-{uuid.uuid4().hex}.db")
                # Separate reader sees committed state. The reserved write lock
                # prevents a change between that snapshot and the migration.
                self.migration_backup = _copy(self.path, target, allow_legacy=True)
            for step in range(version + 1, VERSION + 1):
                for statement in MIGRATIONS[step]:
                    conn.execute(statement)
                conn.execute(f"PRAGMA user_version={step}")
            _verify(conn)

    def configure_journal(self, mode):
        """Change persistent journal mode with other clients stopped."""
        if mode not in ("wal", "delete"):
            raise ValueError("journal mode must be wal or delete")
        if mode == "wal" and not wal_supported():
            raise StoreError("WAL requires SQLite 3.51.3 or later")
        with closing(_open(self.path, "rw")) as conn:
            _inspect(conn)
            full_sync(conn)
            pragma = "PRAGMA journal_mode=WAL" if mode == "wal" else "PRAGMA journal_mode=DELETE"
            actual = conn.execute(pragma).fetchone()[0]
            if actual != mode:
                raise StoreError("SQLite did not switch journal mode")
            return actual

    def verify(self):
        """Check SQLite integrity and expected schema. Return the version."""
        with closing(_open(self.path)) as conn:
            return _verify(conn)[0]

    def backup(self, destination):
        return _copy(self.path, destination)

    @classmethod
    def restore(cls, snapshot, destination):
        """Restore into a new file only. Legacy snapshots retain version zero."""
        return _copy(Path(snapshot).resolve(strict=True), destination, allow_legacy=True)

    def events(self, *, after=0, limit=100, pending=False, execution_id=None):
        """Page committed events in local sequence order."""
        if type(after) is not int or not 0 <= after < 2**63:
            raise ValueError("invalid cursor")
        if type(limit) is not int or not 1 <= limit <= 1000:
            raise ValueError("limit must be between 1 and 1000")
        query = "SELECT * FROM salt_events WHERE seq > ?"
        if self.version == COMPACT_VERSION:
            query = """SELECT seq, event_id, execution_id, item_index,
                       'result_committed' AS kind, created_utc, acknowledged_utc
                       FROM salt_events JOIN salt_executions USING(execution_key)
                       WHERE seq > ?"""
        args = [after]
        if pending:
            query += " AND acknowledged_utc IS NULL"
        if execution_id is not None:
            query += " AND execution_id=?"
            args.append(execution_id)
        with closing(_open(self.path)) as conn:
            conn.row_factory = sqlite3.Row
            return [dict(row) for row in conn.execute(query + " ORDER BY seq LIMIT ?", (*args, limit))]

    def acknowledge(self, event_id):
        """True only for the first acknowledgment. Reject unknown IDs."""
        return bool(self.acknowledge_many([event_id]))

    def acknowledge_many(self, event_ids):
        """Mark up to 1,000 deliveries atomically. Return newly acknowledged count."""
        if isinstance(event_ids, (str, bytes)):
            raise ValueError("expected a collection of event IDs")
        unique = set()
        for i, event_id in enumerate(event_ids):
            if i >= 1000 or not isinstance(event_id, str) or len(event_id) > 128:
                raise ValueError("invalid acknowledgment batch")
            unique.add(event_id)
        if not unique:
            return 0
        ids = sorted(unique)
        count = 0
        with closing(_open(self.path, "rw")) as conn, conn:
            full_sync(conn)
            conn.execute("BEGIN IMMEDIATE")
            # Legacy SQLite builds permit as few as 999 parameters.
            for start in range(0, len(ids), 500):
                chunk = ids[start:start + 500]
                marks = ",".join("?" for _ in chunk)
                predicate = f"event_id IN ({marks})"
                found = conn.execute("SELECT count(*) FROM salt_events WHERE " + predicate,
                                     chunk).fetchone()[0]
                if found != len(chunk):
                    raise KeyError("unknown event")
                count += conn.execute(
                    "UPDATE salt_events SET acknowledged_utc=CURRENT_TIMESTAMP "
                    "WHERE acknowledged_utc IS NULL AND " + predicate, chunk).rowcount
        return count
