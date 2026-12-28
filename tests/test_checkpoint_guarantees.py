from contextlib import closing
from itertools import count
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import salt


class Checkpoints(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "job.slt"
        self.db = self.path.with_suffix(".db")
        self.path.write_text(json.dumps(dict(version=1, operation="uppercase", items=["x"] * 8)))

    def test_zero_means_per_item(self):
        t = salt.execute(self.path, self.db, adaptive=True, max_replay=0)["telemetry"]
        self.assertEqual(t["max_recompute_items"], 1)
        self.assertEqual(t["checkpoints"], 8)

    def _adaptive_run(self, seconds_per_commit):
        # Keep SQLite writes real. Control only the runtime's elapsed-time readings
        # so a busy CI disk cannot accidentally select a different batch policy.
        with patch("salt_runtime.core.serial.time") as clock:
            clock.perf_counter.side_effect = count(0, seconds_per_commit)
            result = salt.execute(self.path, self.db, batch_size=9, adaptive=True,
                                  max_replay=4, target_checkpoint_ms=100)
        self.assertEqual(result["results"], ["X"] * 8)
        self.assertEqual(result["telemetry"]["max_recompute_items"], 4)
        self.assertEqual(salt.execute(self.path, self.db)["newly_processed"], 0)
        return result["telemetry"]

    def test_adaptive_ceiling(self):
        t = self._adaptive_run(0.010)
        self.assertEqual(t["checkpoints"], 2)  # 4 + 4
        self.assertEqual(t["final_batch_size"], 4)

    def test_slow_commits_reduce_batch_size(self):
        t = self._adaptive_run(0.200)
        self.assertEqual(t["checkpoints"], 4)  # 4 + 2 + 1 + 1
        self.assertEqual(t["final_batch_size"], 1)

    def test_fixed_ceiling(self):
        t = salt.execute(self.path, self.db, batch_size=3)["telemetry"]
        self.assertEqual(t["max_uncommitted_items"], 3)

    def test_interrupted_commit(self):
        connect = sqlite3.connect
        class Interrupted(sqlite3.Connection):
            def commit(self):
                if self.total_changes > 2:
                    raise InterruptedError()
                super().commit()
        with patch("sqlite3.connect", lambda p: connect(p, factory=Interrupted)):
            with self.assertRaises(InterruptedError):
                salt.execute(self.path, self.db, batch_size=2)
        self.assertEqual(salt.execute(self.path, self.db)["newly_processed"], 6)

    def test_sqlite_full_and_recovery(self):
        salt.execute(self.path, self.db, max_items=0)
        self.path.write_text(json.dumps(dict(version=1, operation="uppercase", items=["x"*80000])))
        connect = sqlite3.connect
        def constrained(path):
            db = connect(path)
            pages = db.execute("PRAGMA page_count").fetchone()[0]
            db.execute(f"PRAGMA max_page_count={pages}")
            return db
        with patch("sqlite3.connect", constrained):
            with self.assertRaisesRegex(sqlite3.OperationalError, "full"):
                salt.execute(self.path, self.db)
        with closing(connect(self.db)) as db:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        self.assertEqual(salt.execute(self.path, self.db)["newly_processed"], 1)
