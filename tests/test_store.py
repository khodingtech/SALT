from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import salt
import salt_concurrent as runtime
from salt_runtime.store import Store, StoreError
from salt_runtime.store.schema import MIGRATIONS


JOB = Path(__file__).resolve().parents[1] / "examples/hello.slt"


class StoreTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.db = self.root / "test #é.db"

    def query(self, sql, path=None):
        with closing(sqlite3.connect(path or self.db)) as db, db:
            return db.execute(sql).fetchall()

    def test_new_and_repeat(self):
        store = Store(self.db)
        self.assertEqual(store.verify(), 1)
        self.assertIsNone(store.migration_backup)
        self.assertIsNone(Store(self.db).migration_backup)

    def test_legacy_resume_and_restore(self):
        salt.execute(JOB, self.db, max_items=1)
        runtime.initialize(JOB, self.db)
        self.assertEqual(self.query("PRAGMA user_version"), [(0,)])
        store = Store(self.db)
        self.assertEqual(store.events(), [])
        report = salt.execute(JOB, self.db)
        self.assertEqual(report["newly_processed"], 2)
        self.assertEqual([e["item_index"] for e in store.events()], [1, 2])
        old = Store.restore(store.migration_backup, self.root / "legacy.db")
        self.assertEqual(self.query("PRAGMA user_version", old), [(0,)])
        self.assertEqual(salt.execute(JOB, old)["newly_processed"], 2)

    def test_concurrent_upgrade_with_live_lease(self):
        job, _ = runtime.initialize(JOB, self.db)
        with closing(runtime.connect(self.db)) as db:
            idx, _, _, token = runtime.claim(db, job, "a", 60)
        store = Store(self.db)
        with closing(runtime.connect(self.db)) as db:
            self.assertFalse(runtime.finish(db, job, idx, "a", "wrong", "bad"))
            self.assertEqual(store.events(), [])
            self.assertTrue(runtime.finish(db, job, idx, "a", token, "ACORNHOEK"))
        self.assertEqual(len(store.events()), 1)

    def test_failed_migration_rolls_back(self):
        salt.execute(JOB, self.db)
        with patch.dict(MIGRATIONS, {1: MIGRATIONS[1] + ("INVALID SQL",)}):
            with self.assertRaises(sqlite3.Error):
                Store(self.db)
        self.assertEqual(self.query("PRAGMA user_version"), [(0,)])
        self.assertEqual(self.query("SELECT name FROM sqlite_master WHERE type='table'"), [("results",)])
        self.assertEqual(salt.execute(JOB, self.db)["newly_processed"], 0)

    def test_failed_backup_blocks_migration(self):
        salt.execute(JOB, self.db)
        with patch("salt_runtime.store.database.os.link", side_effect=OSError):
            with self.assertRaises(OSError):
                Store(self.db)
        self.assertEqual(self.query("PRAGMA user_version"), [(0,)])

    def test_unknown_version(self):
        self.query("PRAGMA user_version=88")
        with self.assertRaises(StoreError):
            Store(self.db)
        self.assertEqual(self.query("PRAGMA user_version"), [(88,)])

    def test_unrelated_state(self):
        self.query("CREATE TABLE results (other TEXT)")
        with self.assertRaises(StoreError):
            Store(self.db)

    def test_missing_trigger(self):
        store = Store(self.db)
        self.query("DROP TRIGGER salt_worker_commit")
        with self.assertRaises(StoreError):
            store.verify()
        with self.assertRaises(StoreError):
            Store(self.db)

    def test_atomic_commit(self):
        Store(self.db)
        self.query("""CREATE TRIGGER reject_event BEFORE INSERT ON salt_events
                      WHEN NEW.item_index=1 BEGIN SELECT RAISE(ABORT,'injected'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            salt.execute(JOB, self.db, batch_size=3)
        self.assertEqual(self.query("SELECT * FROM results"), [])
        self.assertEqual(self.query("SELECT * FROM salt_events"), [])

    def test_rollback_concurrent(self):
        store = Store(self.db)
        job, _ = runtime.initialize(JOB, self.db)
        with closing(runtime.connect(self.db)) as db:
            idx, _, _, token = runtime.claim(db, job, "a", 60)
            self.query("""CREATE TRIGGER reject_event BEFORE INSERT ON salt_events
                          BEGIN SELECT RAISE(ABORT,'injected'); END""")
            with self.assertRaises(sqlite3.IntegrityError):
                runtime.finish(db, job, idx, "a", token, "ACORNHOEK")
            self.assertEqual(runtime.stats(db, job)["claimed"], 1)
        self.assertEqual(store.events(), [])

    def test_stable_identity_and_recovery(self):
        store = Store(self.db)
        report = runtime.orchestrate(JOB, self.db, workers=1, lease_seconds=.5,
                                     inject_first_worker_crash=True)
        second = runtime.orchestrate(JOB, self.db, workers=2, schedule="balanced")
        self.assertEqual(report["execution_id"], second["execution_id"])
        serial = salt.execute(JOB, self.db)
        self.assertNotEqual(serial["execution_id"], report["execution_id"])
        self.assertEqual(len(store.events(execution_id=serial["execution_id"])), 3)
        events = store.events()
        self.assertEqual(len({r["event_id"] for r in events}), 6)
        self.assertNotIn("ACORNHOEK", str(events))

    def test_outbox_acknowledgments(self):
        store = Store(self.db)
        salt.execute(JOB, self.db)
        first, = store.events(limit=1)
        self.assertEqual(len(store.events(after=first["seq"])), 2)
        event = first["event_id"]
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(store.acknowledge, [event, event])), [False, True])
        self.assertEqual(len(Store(self.db).events(pending=True)), 2)
        self.assertEqual(len(store.events()), 3)
        with self.assertRaises(KeyError):
            store.acknowledge("missing")

    def test_snapshot_ack_state(self):
        store = Store(self.db)
        salt.execute(JOB, self.db)
        store.acknowledge(store.events()[0]["event_id"])
        backup = store.backup(self.root / "snapshot.db")
        restored = Store(Store.restore(backup, self.root / "restored.db"))
        self.assertEqual(store.events(), restored.events())
        self.assertEqual(len(restored.events(pending=True)), 2)
        with self.assertRaises(FileExistsError):
            store.backup(backup)
        with self.assertRaises(FileExistsError):
            Store.restore(backup, self.db)

    def test_corrupt_restore(self):
        bad = self.root / "bad.db"
        bad.write_bytes(b"not a SQLite file")
        with self.assertRaises(sqlite3.DatabaseError):
            Store.restore(bad, self.db)
        self.assertFalse(self.db.exists())

    def test_invalid_limits(self):
        store = Store(self.db)
        for args in (dict(limit=0), dict(limit=1001), dict(limit=True), dict(after=-1)):
            with self.assertRaises(ValueError):
                store.events(**args)
