"""Standalone tests for the optional RAG prototype; no services or dependencies."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest import mock

from tools import salt_rag
from tools import _salt_rag_core, _salt_rag_index, _salt_rag_ollama


class SaltRagPrototypeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.docs = self.base / "docs"
        self.docs.mkdir()
        self.db = self.base / "rag-index.sqlite3"

    def put(self, name: str, text: str) -> Path:
        path = self.docs / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def test_index_retrieves_source_lines_and_handles_no_hits(self) -> None:
        self.put("sub/safety.md", "# Safety\n\nThe runner refuses arbitrary code execution.\n")
        self.put("notes.txt", "Jobs use durable checkpoints.\n")
        report = salt_rag.index_documents(self.docs, self.db)
        self.assertEqual(report.indexed_files, 2)
        self.assertEqual(report.chunks, 2)
        hits = salt_rag.search(self.db, "arbitrary code execution")
        self.assertTrue(hits)
        self.assertEqual(hits[0].source, "sub/safety.md")
        self.assertEqual(hits[0].citation, "sub/safety.md:L1-L3")
        self.assertIn("arbitrary code execution", hits[0].text)
        self.assertEqual(salt_rag.search(self.db, "unrelated quantum banana"), [])
        self.assertIn("No relevant source text", salt_rag._format_hits([]))

    def test_documented_sample_query_finds_sample_source(self) -> None:
        sample_root = Path(__file__).resolve().parents[1] / 'examples' / 'rag_docs'
        salt_rag.index_documents(sample_root, self.db)
        hits = salt_rag.search(self.db, 'How does SALT handle arbitrary code?')
        self.assertTrue(hits)
        self.assertEqual(hits[0].source, 'runner-safety.txt')

    def test_skips_unsafe_unsupported_and_hidden_files(self) -> None:
        self.put("good.md", "safe searchable text")
        self.put(".private.md", "secretword")
        self.put("image.png", "secretword")
        self.put("bad.md", "")
        (self.docs / "bad.md").write_bytes(b"\xff")
        self.put("nul.txt", "")
        (self.docs / "nul.txt").write_bytes(b"unsafe\x00bytes")
        self.put(".hidden/secret.md", "secretword")
        (self.docs / "large.txt").write_bytes(b"x" * (salt_rag.MAX_FILE_BYTES + 1))
        outside = self.base / "outside.md"
        outside.write_text("secretword", encoding="utf-8")
        try:
            (self.docs / "link.md").symlink_to(outside)
        except (OSError, NotImplementedError):
            pass
        report = salt_rag.index_documents(self.docs, self.db)
        self.assertEqual(report.indexed_files, 1)
        self.assertGreaterEqual(report.skipped_files, 3)
        self.assertEqual(salt_rag.search(self.db, "safe searchable" )[0].source, "good.md")
        self.assertEqual(salt_rag.search(self.db, "secretword"), [])

    def test_directory_entry_cap_skips_oversized_directory(self) -> None:
        self.put("one.md", "alpha")
        self.put("two.md", "beta")
        with mock.patch.object(_salt_rag_core, "MAX_ENTRIES_PER_DIRECTORY", 1):
            report = salt_rag.index_documents(self.docs, self.db)
        self.assertEqual(report.indexed_files, 0)
        self.assertEqual(report.skipped_files, 1)
        self.assertEqual(salt_rag.search(self.db, "alpha"), [])

    def test_database_must_be_separate_and_unrelated_sqlite_is_refused(self) -> None:
        self.put("doc.md", "hello")
        with self.assertRaisesRegex(salt_rag.RagError, "outside the document tree"):
            salt_rag.index_documents(self.docs, self.docs / "index.sqlite3")
        unrelated = self.base / "existing.sqlite3"
        connection = sqlite3.connect(unrelated)
        try:
            connection.execute("CREATE TABLE unrelated (value TEXT)")
            connection.commit()
        finally:
            connection.close()
        with self.assertRaisesRegex(salt_rag.RagError, "non-RAG SQLite database"):
            salt_rag.index_documents(self.docs, unrelated)
        connection = sqlite3.connect(unrelated)
        try:
            self.assertEqual(connection.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchone()[0], "unrelated")
        finally:
            connection.close()

    def test_reindex_is_atomic_on_failure(self) -> None:
        self.put("doc.md", "original citation text")
        salt_rag.index_documents(self.docs, self.db)
        self.put("doc.md", "replacement only text")
        actual_connect = sqlite3.connect

        class FailingConnection:
            def __init__(self, inner: sqlite3.Connection) -> None:
                self.inner = inner
            def execute(self, *args, **kwargs):
                return self.inner.execute(*args, **kwargs)
            def executemany(self, *args, **kwargs):
                raise sqlite3.OperationalError("simulated insert failure")
            def commit(self):
                return self.inner.commit()
            def rollback(self):
                return self.inner.rollback()
            def close(self):
                return self.inner.close()

        def make_failing(path: Path) -> FailingConnection:
            return FailingConnection(actual_connect(path, timeout=5.0))

        with mock.patch.object(_salt_rag_index, "connect", side_effect=lambda path: make_failing(path)):
            with self.assertRaisesRegex(sqlite3.OperationalError, "simulated"):
                salt_rag.index_documents(self.docs, self.db)
        self.assertEqual(salt_rag.search(self.db, "original citation")[0].text, "original citation text")
        self.assertEqual(salt_rag.search(self.db, "replacement only"), [])

    def test_local_ollama_is_mocked_loopback_and_never_pulls(self) -> None:
        hit = salt_rag.Hit("safety.md", 2, 5, "Do not execute arbitrary task code.", 1.25)
        responses = [
            {"models": [{"name": "testmodel:latest"}]},
            {"response": "The runner avoids arbitrary task code execution. [safety.md:L2-L5]"},
        ]
        calls: list[tuple[str, bytes | None, float, int]] = []

        def fake_request(url: str, data: bytes | None, timeout: float, cap: int):
            calls.append((url, data, timeout, cap))
            return responses.pop(0)

        with mock.patch.object(_salt_rag_ollama, "local_json", side_effect=fake_request):
            answer = salt_rag.generate_local_answer(
                "What is avoided?", [hit], "testmodel:latest", "http://127.0.0.1:11434", timeout=3
            )
        self.assertIn("safety.md:L2-L5", answer)
        self.assertEqual(len(calls), 2)
        self.assertTrue(calls[0][0].endswith("/api/tags"))
        self.assertTrue(calls[1][0].endswith("/api/generate"))
        request = json.loads(calls[1][1].decode("utf-8"))
        self.assertFalse(request["stream"])
        self.assertEqual(request["options"]["num_predict"], 300)
        self.assertIn("safety.md:L2-L5", request["prompt"])
        self.assertIn("does not train", request["prompt"])

    def test_model_absence_and_non_loopback_fail_before_generation(self) -> None:
        hit = salt_rag.Hit("doc.md", 1, 1, "source", 1.0)
        with mock.patch.object(_salt_rag_ollama, "local_json", return_value={"models": []}) as call:
            with self.assertRaisesRegex(salt_rag.RagError, "not already present"):
                salt_rag.generate_local_answer("question", [hit], "missing")
            self.assertEqual(call.call_count, 1)  # /api/tags only; no pull or generate
        with mock.patch.object(salt_rag, "_local_json") as call:
            with self.assertRaisesRegex(salt_rag.RagError, "loopback"):
                salt_rag.generate_local_answer("question", [hit], "model", "http://example.com:11434")
            call.assert_not_called()

    def test_no_evidence_never_calls_model(self) -> None:
        with mock.patch.object(salt_rag, "_local_json") as call:
            with self.assertRaisesRegex(salt_rag.RagError, "without evidence"):
                salt_rag.generate_local_answer("question", [], "model")
            call.assert_not_called()

    def test_query_and_limit_bounds(self) -> None:
        self.put("doc.txt", "one two")
        salt_rag.index_documents(self.docs, self.db)
        for query, limit in (("x" * (salt_rag.MAX_QUERY_CHARS + 1), 5), ("q", 0), ("q", 9)):
            with self.assertRaises(salt_rag.RagError):
                salt_rag.search(self.db, query, limit)


if __name__ == "__main__":
    unittest.main()
