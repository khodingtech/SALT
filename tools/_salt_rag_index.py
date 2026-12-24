"""Safe indexing and isolated SQLite persistence for the RAG prototype."""
from __future__ import annotations

import os
from pathlib import Path
import sqlite3

from . import _salt_rag_core as core

RagError = core.RagError
IndexReport = core.IndexReport


def prepare_database_path(db_path: str | os.PathLike[str], root: Path) -> Path:
    db = Path(db_path).expanduser()
    if db.is_symlink():
        raise RagError("Database path must not be a symbolic link.")
    parent = db.parent.resolve()
    resolved = parent / db.name
    try:
        resolved.relative_to(root)
    except ValueError:
        pass
    else:
        raise RagError("Keep the RAG index database outside the document tree.")
    if resolved.exists() and not resolved.is_file():
        raise RagError("Database path must be a regular file.")
    return resolved


def connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.is_symlink():
        raise RagError("Database path must not be a symbolic link.")
    existed = db_path.exists()
    connection = sqlite3.connect(db_path, timeout=5.0)
    connection.execute("PRAGMA busy_timeout = 5000")
    app_id = connection.execute("PRAGMA application_id").fetchone()[0]
    if app_id not in (0, core.APP_ID):
        connection.close()
        raise RagError("Refusing to use a SQLite database owned by another application.")
    if existed and app_id == 0:
        tables = connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
        if tables:
            connection.close()
            raise RagError("Refusing to reuse a non-RAG SQLite database; choose a separate file.")
    return connection


def index_documents(doc_root: str | os.PathLike[str], db_path: str | os.PathLike[str]) -> IndexReport:
    """Safely scan and atomically replace the prototype's separate local index."""
    root = core.safe_root(doc_root)
    database = prepare_database_path(db_path, root)
    files, skipped = core.collect_files(root)
    records: list[tuple[str, int, int, str]] = []
    for source, raw in files:
        text = raw.decode("utf-8")
        records.extend(core.make_chunks(source, text))
        if len(records) > core.MAX_CHUNKS:
            raise RagError(f"Index would exceed the {core.MAX_CHUNKS}-chunk safety limit.")

    connection = connect(database)
    try:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute("PRAGMA application_id = %d" % core.APP_ID)
        connection.execute(
            "CREATE TABLE IF NOT EXISTS chunks ("
            "id INTEGER PRIMARY KEY, source TEXT NOT NULL, start_line INTEGER NOT NULL, "
            "end_line INTEGER NOT NULL, text TEXT NOT NULL)"
        )
        columns = {row[1] for row in connection.execute("PRAGMA table_info(chunks)")}
        if columns != {"id", "source", "start_line", "end_line", "text"}:
            raise RagError("Existing RAG index has an unexpected schema; refusing to alter it.")
        connection.execute("DELETE FROM chunks")
        connection.executemany(
            "INSERT INTO chunks(source, start_line, end_line, text) VALUES (?, ?, ?, ?)", records
        )
        connection.execute("CREATE INDEX IF NOT EXISTS chunks_source_idx ON chunks(source)")
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()

    return IndexReport(len(files), len(records), skipped, sum(len(raw) for _, raw in files))
