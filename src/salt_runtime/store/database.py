"""Local SQLite storage. No background service or automatic network delivery."""
from contextlib import closing
from functools import lru_cache
import os
from pathlib import Path
import sqlite3
import tempfile
import uuid

from .schema import BASE, MIGRATIONS, VERSION


class StoreError(RuntimeError):
    """Unsupported schema, missing state or failed integrity check."""


def _ddl(conn):
    return dict(conn.execute("SELECT name, sql FROM sqlite_master "
                             "WHERE name NOT GLOB 'sqlite_*' AND sql IS NOT NULL"))


@lru_cache(maxsize=2)
def _expected(version):
    with closing(sqlite3.connect(":memory:")) as model:
        for statement in BASE:
            model.execute(statement)
        for step in range(1, version + 1):
            for statement in MIGRATIONS[step]:
                model.execute(statement)
        return _ddl(model)


def _inspect(conn, *, allow_legacy=False):
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version != VERSION and not (allow_legacy and 0 <= version < VERSION):
        raise StoreError("unsupported database version")
    objects = _ddl(conn)
    expected = _expected(version)
    if not objects.items() <= expected.items() or (version and objects != expected):
        raise StoreError("unrecognized or incomplete SALT schema")
    return version, bool(objects)


def _verify(conn, *, allow_legacy=False):
    if conn.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise StoreError("SQLite integrity check failed")
    return _inspect(conn, allow_legacy=allow_legacy)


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
    def __init__(self, database):
        self.path = Path(database).resolve()
        self.migration_backup = None
        with closing(_open(self.path, "rwc")) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            version, populated = _inspect(conn, allow_legacy=True)
            if version == VERSION:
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
        with closing(_open(self.path, "rw")) as conn, conn:
            changed = conn.execute("UPDATE salt_events SET acknowledged_utc=CURRENT_TIMESTAMP "
                                   "WHERE event_id=? AND acknowledged_utc IS NULL", (event_id,))
            if changed.rowcount:
                return True
            if not conn.execute("SELECT 1 FROM salt_events WHERE event_id=?", (event_id,)).fetchone():
                raise KeyError("unknown event")
            return False
