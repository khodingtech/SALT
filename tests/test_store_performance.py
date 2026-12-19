from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import salt
import salt_concurrent as runtime
from salt_runtime.store import Store, StoreError
from salt_runtime.store.journal import full_sync, wal_supported


class StoreWriteTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.job = self.root / "sample.slt"
        self.db = self.root / "state.db"
        self.store = Store(self.db)

    def populate(self, n=5):
        self.job.write_text(json.dumps(dict(version=1, operation="uppercase", items=["x"]*n)))
        salt.execute(self.job, self.db, batch_size=64)
        return [r["event_id"] for r in self.store.events(limit=1000)]

    def test_repeat_and_duplicate(self):
        ids = self.populate()
        self.assertEqual(self.store.acknowledge_many(ids + ids), 5)
        self.assertEqual(self.store.acknowledge_many(ids), 0)
        self.assertFalse(self.store.acknowledge(ids[0]))
        self.assertEqual(self.store.events(pending=True), [])

    def test_empty_and_invalid(self):
        self.assertEqual(self.store.acknowledge_many([]), 0)
        for value in ("abc", [None], ["a"]*1001, ["x"*129]):
            with self.assertRaises(ValueError):
                self.store.acknowledge_many(value)

    def test_rollback_across_chunks(self):
        ids = self.populate(999)
        with self.assertRaises(KeyError):
            self.store.acknowledge_many(ids + ["zz"])
        self.assertEqual(len(self.store.events(pending=True, limit=1000)), 999)

    def test_overlapping_consumers(self):
        ids = self.populate(1000)
        with ThreadPoolExecutor(2) as pool:
            counts = list(pool.map(self.store.acknowledge_many, [ids[:600], ids[400:]]))
        self.assertEqual(sum(counts), 1000)
        self.assertEqual(len(self.store.events(limit=1000)), 1000)

    def test_default_unchanged(self):
        with closing(sqlite3.connect(self.db)) as conn:
            self.assertEqual(conn.execute("PRAGMA journal_mode").fetchone()[0], "delete")
        for mode in ("off", "memory", "wal; SELECT 1"):
            with self.assertRaises(ValueError):
                self.store.configure_journal(mode)

    def test_old_sqlite(self):
        with patch("sqlite3.sqlite_version_info", (3, 49, 1)):
            with self.assertRaises(StoreError):
                self.store.configure_journal("wal")
        self.assertEqual(self.store.verify(), 1)

    def test_sync_floor(self):
        with closing(sqlite3.connect(self.db)) as conn:
            for value in (1, 2, 3):
                conn.execute(f"PRAGMA synchronous={value}")
                full_sync(conn)
                self.assertEqual(conn.execute("PRAGMA synchronous").fetchone()[0], max(value, 2))

    def test_live_snapshot(self):
        mode = "wal" if wal_supported() else "delete"
        self.assertEqual(self.store.configure_journal(mode), mode)
        with closing(runtime.connect(self.db)) as reader:
            self.assertEqual(reader.execute("PRAGMA journal_mode").fetchone()[0], mode)
            ids = self.populate()
            self.store.acknowledge_many(ids[:3])
            backup = self.store.backup(self.root / "copy.db")
            restored = Store(Store.restore(backup, self.root / "restored.db"))
            self.assertEqual(restored.events(), self.store.events())
            self.assertEqual(len(restored.events(pending=True)), 2)
        self.assertEqual(self.store.configure_journal("delete"), "delete")
        self.assertEqual(len(self.store.events()), 5)

    def test_worker_recovery_and_no_duplicate_events(self):
        self.store.configure_journal("wal" if wal_supported() else "delete")
        self.job.write_text(json.dumps(dict(version=1, operation="uppercase", items=["x"]*64)))
        r = runtime.orchestrate(self.job, self.db, workers=1, batch_size=4,
                                lease_seconds=.6, inject_first_worker_crash=True)
        self.assertEqual(r["worker_restarts"], 1)
        self.assertEqual(r["results"], ["X"]*64)
        self.assertEqual(len(self.store.events()), 64)

    def test_concurrent_writers(self):
        self.store.configure_journal("wal" if wal_supported() else "delete")
        self.job.write_text(json.dumps(dict(version=1, operation="sha256", items=["x"]*256)))
        runtime.orchestrate(self.job, self.db, workers=3, batch_size=8)
        self.assertEqual(self.store.verify(), 1)
        self.assertEqual({r["item_index"] for r in self.store.events(limit=300)}, set(range(256)))
