"""Read-only lexical retrieval for the local RAG index."""
from __future__ import annotations

import math
import os
from pathlib import Path
import sqlite3

from . import _salt_rag_core as core

RagError = core.RagError
Hit = core.Hit


def search(db_path: str | os.PathLike[str], query: str, limit: int = 5) -> list[Hit]:
    if not isinstance(query, str) or not query.strip() or len(query) > core.MAX_QUERY_CHARS:
        raise RagError(f"Query must contain 1-{core.MAX_QUERY_CHARS} characters.")
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= core.MAX_HITS:
        raise RagError(f"Result limit must be between 1 and {core.MAX_HITS}.")
    db = Path(db_path).expanduser()
    if db.is_symlink() or not db.is_file():
        raise RagError("RAG index database does not exist or is unsafe; index documents first.")
    connection = sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True, timeout=5.0)
    try:
        app_id = connection.execute("PRAGMA application_id").fetchone()[0]
        if app_id != core.APP_ID:
            raise RagError("The selected SQLite file is not a SALT RAG prototype index.")
        rows = connection.execute(
            "SELECT source, start_line, end_line, text FROM chunks ORDER BY id LIMIT ?",
            (core.MAX_CHUNKS + 1,),
        ).fetchall()
    except sqlite3.Error as exc:
        raise RagError(f"Cannot read RAG index: {exc}") from exc
    finally:
        connection.close()
    if len(rows) > core.MAX_CHUNKS:
        raise RagError("Index exceeds the configured retrieval safety limit.")

    query_terms = set(core.tokens(query))
    if not query_terms:
        return []
    tokenized = [core.tokens(row[3]) for row in rows]
    doc_frequency: dict[str, int] = {}
    for tokens in tokenized:
        for term in query_terms.intersection(set(tokens)):
            doc_frequency[term] = doc_frequency.get(term, 0) + 1
    average_length = sum(len(tokens) for tokens in tokenized) / max(1, len(tokenized))
    scored: list[Hit] = []
    for row, tokens in zip(rows, tokenized):
        counts: dict[str, int] = {}
        for token in tokens:
            if token in query_terms:
                counts[token] = counts.get(token, 0) + 1
        score = 0.0
        for term, frequency in counts.items():
            frequency_in_docs = doc_frequency.get(term, 0)
            inverse = math.log(1 + (len(rows) - frequency_in_docs + 0.5) / (frequency_in_docs + 0.5))
            norm = frequency * 2.2 / (
                frequency + 1.2 * (0.25 + 0.75 * len(tokens) / max(1.0, average_length))
            )
            score += inverse * norm
        if score > 0:
            scored.append(Hit(row[0], row[1], row[2], row[3], score))
    scored.sort(key=lambda hit: (-hit.score, hit.source.casefold(), hit.start_line, hit.end_line))
    return scored[:limit]
