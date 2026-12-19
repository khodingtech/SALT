"""Local disk tuning. Keep full commit synchronization on every writer."""
import sqlite3


def wal_supported():
    # Conservative version floor for the upstream SQLite WAL-reset fix.
    return sqlite3.sqlite_version_info >= (3, 51, 3)


def full_sync(conn):
    # Never lower an existing EXTRA setting. WAL defaults vary by build.
    if conn.execute("PRAGMA synchronous").fetchone()[0] < 2:
        conn.execute("PRAGMA synchronous=FULL")
