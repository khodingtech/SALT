# Optional RAG prototype (isolated)

This prototype is intentionally outside SALT's operation registry and does not change
job-runner behavior. It uses only Python's standard library and its own SQLite file;
it does not train or update a model. The `tools/salt_rag.py` facade keeps the documented
script CLI and `from tools import salt_rag` imports; implementation is divided between
`tools/_salt_rag_core.py`, `_salt_rag_index.py`, `_salt_rag_search.py`, and
`_salt_rag_ollama.py` so each source file remains small enough for repository tooling.

From the repository root:

```sh
python3 tools/salt_rag.py index --docs examples/rag_docs --db /tmp/salt-rag.sqlite3
python3 tools/salt_rag.py ask --db /tmp/salt-rag.sqlite3 --question "How does SALT handle arbitrary code?"
```

Indexing accepts only regular UTF-8 `.txt`, `.md`, and `.markdown` files. It skips
hidden files/directories, common environment/VCS folders, symlinks, malformed text,
NUL-containing files, and over-limit inputs. Limits are 250 files, 200 directories,
500 entries per directory, 256 KiB per file, 8 MiB total source bytes, and 10,000
chunks; chunks are bounded to 12,000 characters and 80 lines. The RAG database must
be a distinct file outside the document tree, and an existing unrelated SQLite
database is refused. Re-indexing replaces chunks in a single SQLite transaction, so
readers see the previous or new index, not a partial one. Do not point `--db` at SALT's
runtime database.

Search is deterministic local lexical ranking (BM25-style term weighting), not
embedding search. Results include source-relative paths and line ranges. No match
produces an explicit no-evidence response. Retrieval runs offline.

Optional generation uses only an already-installed Ollama model on a literal loopback
IP over HTTP. The client checks `/api/tags` first and will not request generation if
the exact model name is absent; it never pulls or downloads a model. Redirects are
refused, requests have a timeout, the generation limit is 300 tokens, and responses
are capped at 64 KiB. Example, only if Ollama is already running locally with the
named model installed:

```sh
python3 tools/salt_rag.py ask --db /tmp/salt-rag.sqlite3 \
  --question "How does SALT handle arbitrary code?" --ollama-model llama3.2:latest
```

The automated model test uses a mocked local endpoint. No actual model was run as
part of this prototype verification. Retrieved documents are untrusted input; this
prototype only produces text. It does not pass retrieved content to tools or execute it.
