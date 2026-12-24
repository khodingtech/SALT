"""Optional, isolated lexical RAG prototype for SALT (stdlib only).

This facade preserves ``python3 tools/salt_rag.py`` and ``from tools import salt_rag``.
Implementation is split across small private modules for straightforward file handling.
The prototype is deliberately not registered with SALT's operation runner.
"""
from __future__ import annotations

# Direct script execution starts with tools/ on sys.path, not the repository root.
if __package__ in (None, ""):
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import argparse
from pathlib import Path
import sys

from tools import _salt_rag_core as _core
from tools import _salt_rag_index as _index
from tools import _salt_rag_ollama as _ollama
from tools import _salt_rag_search as _search

APP_ID = _core.APP_ID
SUPPORTED_SUFFIXES = _core.SUPPORTED_SUFFIXES
SKIP_DIRS = _core.SKIP_DIRS
MAX_FILES = _core.MAX_FILES
MAX_DIRECTORIES = _core.MAX_DIRECTORIES
MAX_ENTRIES_PER_DIRECTORY = _core.MAX_ENTRIES_PER_DIRECTORY
MAX_FILE_BYTES = _core.MAX_FILE_BYTES
MAX_TOTAL_BYTES = _core.MAX_TOTAL_BYTES
MAX_CHUNKS = _core.MAX_CHUNKS
CHUNK_CHARS = _core.CHUNK_CHARS
CHUNK_LINES = _core.CHUNK_LINES
MAX_QUERY_CHARS = _core.MAX_QUERY_CHARS
MAX_HITS = _core.MAX_HITS
MAX_MODEL_RESPONSE_BYTES = _core.MAX_MODEL_RESPONSE_BYTES
TOKEN_RE = _core.TOKEN_RE
STOP_WORDS = _core.STOP_WORDS
RagError = _core.RagError
IndexReport = _core.IndexReport
Hit = _core.Hit

_tokens = _core.tokens
_safe_root = _core.safe_root
_read_bounded = _core.read_bounded
_collect_files = _core.collect_files
_make_chunks = _core.make_chunks
_prepare_database_path = _index.prepare_database_path
_connect = _index.connect
index_documents = _index.index_documents
search = _search.search
_validated_ollama_url = _ollama.validated_ollama_url
_local_json = _ollama.local_json
generate_local_answer = _ollama.generate_local_answer


def _format_hits(hits: list[Hit]) -> str:
    if not hits:
        return "No relevant source text found; no answer is available from this index."
    return "\n\n".join(f"[{hit.citation}] (lexical score {hit.score:.3f})\n{hit.text}" for hit in hits)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Optional, local-only SALT RAG prototype (not part of SALT runtime).")
    subparsers = parser.add_subparsers(dest="command", required=True)
    index_parser = subparsers.add_parser("index", help="safely index local .txt/.md documents")
    index_parser.add_argument("--docs", required=True, help="document directory")
    index_parser.add_argument("--db", default=".salt_rag/index.sqlite3", help="separate RAG database file")
    ask_parser = subparsers.add_parser("ask", help="retrieve cited excerpts; optionally use local Ollama")
    ask_parser.add_argument("--db", default=".salt_rag/index.sqlite3", help="RAG database file")
    ask_parser.add_argument("--question", required=True)
    ask_parser.add_argument("--limit", type=int, default=5)
    ask_parser.add_argument("--ollama-model", help="optional already-installed local Ollama model")
    ask_parser.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    ask_parser.add_argument("--timeout", type=float, default=15.0)
    args = parser.parse_args(argv)
    try:
        if args.command == "index":
            report = index_documents(args.docs, args.db)
            print(f"Indexed {report.indexed_files} files into {report.chunks} chunks "
                  f"({report.indexed_bytes} bytes); skipped {report.skipped_files} unsafe/over-limit items.")
            print(f"Separate index: {Path(args.db).expanduser()}")
            return 0
        hits = search(args.db, args.question, args.limit)
        if not hits:
            print("No relevant source text found; no answer is available from this index.")
            return 0
        if args.ollama_model:
            print(generate_local_answer(args.question, hits, args.ollama_model, args.ollama_url, args.timeout))
        else:
            print(_format_hits(hits))
            print("\nRetrieval only; no model generation was requested.")
        return 0
    except RagError as exc:
        print(f"RAG error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
