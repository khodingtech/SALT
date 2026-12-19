from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest

import salt
import salt_concurrent as runtime
from salt_runtime.store import Store, StoreError


JOB = Path(__file__).resolve().parents[1] / "examples/hello.slt"


class CompactTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.db = self.root / "state.db"
        self.store = Store(self.db, compact=True)

    def sql(self, statement):
        with closing(sqlite3.connect(self.db)) as conn, conn:
            return conn.execute(statement).fetchall()

    def test_reopen_and_resume(self):
        first = salt.execute(JOB, self.db)
        events = self.store.events()
        self.assertEqual(len(events), 3)
        self.assertEqual(self.sql("SELECT count(*) FROM salt_executions"), [(1,)])
        self.assertEqual(salt.execute(JOB, self.db)["results"], first["results"])
        self.assertEqual(Store(self.db).events(), events)
        self.assertEqual(Store(self.db, compact=True).verify(), 2)

    def test_refuse_implicit_conversion(self):
        for legacy in (True, False):
            path = self.root / f"old-{legacy}.db"
            if not legacy:
                Store(path)
            salt.execute(JOB, path)
            before = path.read_bytes()
            with self.assertRaises(StoreError):
                Store(path, compact=True)
            self.assertEqual(path.read_bytes(), before)

    def test_result_rollback(self):
        self.sql("""CREATE TRIGGER reject_event BEFORE INSERT ON salt_events
                    WHEN NEW.item_index=1 BEGIN SELECT RAISE(ABORT,'fail'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            salt.execute(JOB, self.db, batch_size=3)
        for table in ("results", "salt_events", "salt_executions"):
            self.assertEqual(self.sql("SELECT * FROM " + table), [])

    def test_worker_rollback(self):
        job, _ = runtime.initialize(JOB, self.db)
        with closing(runtime.connect(self.db)) as conn:
            idx, _, _, token = runtime.claim(conn, job, "a", 60)
            self.sql("""CREATE TRIGGER reject_event BEFORE INSERT ON salt_events
                        BEGIN SELECT RAISE(IGNORE); END""")
            with self.assertRaises(sqlite3.IntegrityError):
                runtime.finish(conn, job, idx, "a", token, "ACORNHOEK")
            self.assertEqual(runtime.stats(conn, job)["claimed"], 1)
        self.assertEqual(self.store.events(), [])

    def test_recovery_and_paging(self):
        serial = salt.execute(JOB, self.db)
        worker = runtime.orchestrate(JOB, self.db, workers=1, lease_seconds=.6,
                                     inject_first_worker_crash=True)
        self.assertEqual(worker["results"], serial["results"])
        rows = self.store.events(execution_id=worker["execution_id"])
        self.assertEqual({r["item_index"] for r in rows}, {0, 1, 2})
        self.assertEqual(rows, self.store.events(after=3))
        self.assertEqual(self.store.events(limit=1), self.store.events()[:1])
        self.assertEqual(self.sql("SELECT count(*) FROM salt_executions"), [(2,)])

    def test_snapshot_and_delivery(self):
        salt.execute(JOB, self.db)
        rows = self.store.events()
        self.assertEqual(set(rows[0]), {"seq", "event_id", "execution_id", "item_index",
                                        "kind", "created_utc", "acknowledged_utc"})
        self.assertEqual(rows[0]["kind"], "result_committed")
        self.assertEqual(self.store.acknowledge_many([r["event_id"] for r in rows[:2]]), 2)
        backup = self.store.backup(self.root / "backup")
        restored = Store(Store.restore(backup, self.root / "copy"))
        self.assertEqual(restored.verify(), 2)
        self.assertEqual(restored.events(pending=True), rows[2:])
        self.assertEqual(restored.events(), self.store.events())

    def test_detect_orphans(self):
        salt.execute(JOB, self.db)
        with closing(sqlite3.connect(self.db)) as conn, conn:
            conn.execute("PRAGMA foreign_keys=OFF")
            conn.execute("DELETE FROM salt_executions")
        with self.assertRaises(StoreError):
            self.store.verify()
        with self.assertRaises(StoreError):
            self.store.backup(self.root / "invalid")
