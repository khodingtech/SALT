"""Shared limits, data types, and safe document collection for the RAG prototype."""
from __future__ import annotations

import os
from pathlib import Path
import re
import stat
from dataclasses import dataclass

APP_ID = 0x53414C54  # "SALT"
SUPPORTED_SUFFIXES = {".txt", ".md", ".markdown"}
SKIP_DIRS = {".git", ".hg", ".svn", ".venv", "venv", "__pycache__", "node_modules"}
MAX_FILES = 250
MAX_DIRECTORIES = 200
MAX_ENTRIES_PER_DIRECTORY = 500
MAX_FILE_BYTES = 256 * 1024
MAX_TOTAL_BYTES = 8 * 1024 * 1024
MAX_CHUNKS = 10_000
CHUNK_CHARS = 12_000
CHUNK_LINES = 80
MAX_QUERY_CHARS = 500
MAX_HITS = 8
MAX_MODEL_RESPONSE_BYTES = 64 * 1024
TOKEN_RE = re.compile(r"[^\W_]+", re.UNICODE)
STOP_WORDS = frozenset({
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "could", "do",
    "does", "for", "from", "how", "in", "is", "it", "of", "on", "or", "the",
    "this", "to", "was", "were", "what", "when", "where", "which", "who", "why", "with",
})


class RagError(ValueError):
    """Expected input, safety, database, or local-model error."""


@dataclass(frozen=True)
class IndexReport:
    indexed_files: int
    chunks: int
    skipped_files: int
    indexed_bytes: int


@dataclass(frozen=True)
class Hit:
    source: str
    start_line: int
    end_line: int
    text: str
    score: float

    @property
    def citation(self) -> str:
        return f"{self.source}:L{self.start_line}-L{self.end_line}"


def tokens(text: str) -> list[str]:
    return [token for raw in TOKEN_RE.findall(text) if (token := raw.casefold()) not in STOP_WORDS]


def safe_root(value: str | os.PathLike[str]) -> Path:
    raw = Path(value).expanduser()
    if raw.is_symlink():
        raise RagError("Document root must not be a symbolic link.")
    try:
        root = raw.resolve(strict=True)
    except OSError as exc:
        raise RagError(f"Cannot resolve document root: {exc}") from exc
    if not root.is_dir():
        raise RagError("Document root must be a directory.")
    return root


def read_bounded(path: Path, root: Path) -> bytes:
    """Open a regular in-root file without following a final-component symlink."""
    try:
        resolved = path.resolve(strict=True)
        resolved.relative_to(root)
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
        fd = os.open(path, flags)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode):
                raise RagError("not a regular file")
            if info.st_size > MAX_FILE_BYTES:
                raise RagError("file exceeds per-file byte limit")
            data = bytearray()
            while len(data) <= MAX_FILE_BYTES:
                block = os.read(fd, min(64 * 1024, MAX_FILE_BYTES + 1 - len(data)))
                if not block:
                    break
                data.extend(block)
            if len(data) > MAX_FILE_BYTES:
                raise RagError("file exceeds per-file byte limit")
            return bytes(data)
        finally:
            os.close(fd)
    except RagError:
        raise
    except (OSError, ValueError) as exc:
        raise RagError(f"unsafe or unreadable file: {exc}") from exc


def collect_files(root: Path) -> tuple[list[tuple[str, bytes]], int]:
    files: list[tuple[str, bytes]] = []
    skipped = 0
    total_bytes = 0
    stack = [root]
    directories_seen = 0
    while stack:
        directory = stack.pop()
        directories_seen += 1
        if directories_seen > MAX_DIRECTORIES:
            skipped += 1
            continue
        try:
            with os.scandir(directory) as iterator:
                entries = []
                for entry in iterator:
                    entries.append(entry)
                    if len(entries) > MAX_ENTRIES_PER_DIRECTORY:
                        break
            if len(entries) > MAX_ENTRIES_PER_DIRECTORY:
                skipped += 1
                continue
            entries.sort(key=lambda item: item.name.casefold(), reverse=True)
        except OSError:
            skipped += 1
            continue
        for entry in entries:
            if entry.name.startswith("."):
                continue
            try:
                if entry.is_symlink():
                    skipped += 1
                    continue
                if entry.is_dir(follow_symlinks=False):
                    if entry.name.casefold() not in SKIP_DIRS:
                        if directories_seen + len(stack) >= MAX_DIRECTORIES:
                            skipped += 1
                        else:
                            stack.append(Path(entry.path))
                    continue
                if not entry.is_file(follow_symlinks=False):
                    continue
                path = Path(entry.path)
                if path.suffix.casefold() not in SUPPORTED_SUFFIXES:
                    continue
                if len(files) >= MAX_FILES:
                    skipped += 1
                    continue
                raw = read_bounded(path, root)
                if total_bytes + len(raw) > MAX_TOTAL_BYTES:
                    skipped += 1
                    continue
                text = raw.decode("utf-8", errors="strict")
                if "\x00" in text:
                    skipped += 1
                    continue
                files.append((path.relative_to(root).as_posix(), raw))
                total_bytes += len(raw)
            except (RagError, UnicodeDecodeError, OSError, ValueError):
                skipped += 1
    files.sort(key=lambda row: row[0].casefold())
    return files, skipped


def make_chunks(source: str, text: str) -> list[tuple[str, int, int, str]]:
    lines = text.splitlines()
    chunks: list[tuple[str, int, int, str]] = []
    current: list[str] = []
    current_chars = 0
    start_line = 1
    last_line = 0

    def flush() -> None:
        nonlocal current, current_chars, start_line
        if current:
            chunks.append((source, start_line, last_line, "\n".join(current)))
            current = []
            current_chars = 0

    for line_number, line in enumerate(lines or [""], start=1):
        pieces = [line[i:i + CHUNK_CHARS] for i in range(0, len(line), CHUNK_CHARS)] or [""]
        for piece in pieces:
            if current and (len(current) >= CHUNK_LINES or current_chars + len(piece) + 1 > CHUNK_CHARS):
                flush()
            if not current:
                start_line = line_number
            current.append(piece)
            current_chars += len(piece) + 1
            last_line = line_number
            if len(chunks) >= MAX_CHUNKS:
                raise RagError(f"Index would exceed the {MAX_CHUNKS}-chunk safety limit.")
    flush()
    return chunks
