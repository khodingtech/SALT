"""Bulk coordination tests, including independent process crash recovery."""
from contextlib import closing
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

from salt_concurrent import (connect, initialize, claim_batch, finish_batch,
                             orchestrate, results)


class BulkTests(unittest.TestCase):
    def job(self, folder, count=30):
        path = Path(folder) / "bulk.slt"
        path.write_text(json.dumps({"version": 1, "operation": "uppercase",
                                    "items": [f"item-{i}" for i in range(count)]}),
                        encoding="utf-8")
        return path

    def test_batch_sizes_with_independent_workers(self):
        for batch_size in (1, 5, 10, 25, 50):
            with self.subTest(batch_size=batch_size), tempfile.TemporaryDirectory() as folder:
                path = self.job(folder)
                db = Path(folder) / "work.db"
                output = orchestrate(path, db, workers=3, batch_size=batch_size)
                self.assertEqual(output["completed"], 30)
                self.assertEqual(output["attempts"], 30)
                self.assertEqual(output["results"], [f"ITEM-{i}" for i in range(30)])
                second = orchestrate(path, db, workers=2, batch_size=batch_size)
                self.assertEqual(second["attempts"], 30)

    def test_claim_batch_is_atomic(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.job(folder, 9)
            db = Path(folder) / "atomic.db"
            key, _ = initialize(path, db)
            with closing(connect(db)) as first, closing(connect(db)) as second:
                a = claim_batch(first, key, "a", 5, 5)
                b = claim_batch(second, key, "b", 5, 5)
                self.assertEqual(len(a), 5)
                self.assertEqual(len(b), 4)
                self.assertFalse(set(t[0] for t in a) & set(t[0] for t in b))

    def test_fenced_bulk_results(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.job(folder, 4)
            db = Path(folder) / "fence.db"
            key, _ = initialize(path, db)
            with closing(connect(db)) as connection:
                old = claim_batch(connection, key, "old", 0.15, 4)
                time.sleep(0.2)
                new = claim_batch(connection, key, "new", 3, 4)
                self.assertEqual(len(new), 4)
                self.assertEqual(finish_batch(connection, key, "old",
                                 [(idx, token, "BAD") for idx, _, _, token in old]), 0)
                self.assertEqual(finish_batch(connection, key, "new",
                                 [(idx, token, item.upper()) for idx, item, _, token in new]), 4)
                self.assertEqual(results(db, key)["results"],
                                 [f"ITEM-{i}" for i in range(4)])

    def test_crash_after_bulk_claim_recovery(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.job(folder, 12)
            db = Path(folder) / "crash.db"
            key, _ = initialize(path, db)
            script = Path(__file__).resolve().parents[1] / "salt_concurrent.py"
            crashed = subprocess.run(
                [sys.executable, str(script), "worker", "--db", str(db),
                 "--job", key, "--batch-size", "5", "--lease-seconds", "0.3",
                 "--crash-after-claim"], capture_output=True, text=True)
            self.assertEqual(crashed.returncode, 77, crashed.stderr)
            time.sleep(0.4)
            recovered = orchestrate(path, db, workers=2, batch_size=5, lease_seconds=1)
            self.assertEqual(recovered["completed"], 12)
            self.assertEqual(recovered["attempts"], 17)

    def test_crash_after_compute_before_bulk_commit(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.job(folder, 8)
            db = Path(folder) / "crash.db"
            key, _ = initialize(path, db)
            script = Path(__file__).resolve().parents[1] / "salt_concurrent.py"
            crashed = subprocess.run(
                [sys.executable, str(script), "worker", "--db", str(db),
                 "--job", key, "--batch-size", "5", "--lease-seconds", "0.3",
                 "--crash-after-compute"], capture_output=True, text=True)
            self.assertEqual(crashed.returncode, 78, crashed.stderr)
            self.assertEqual(results(db, key)["completed"], 0)
            time.sleep(0.4)
            recovered = orchestrate(path, db, workers=2, batch_size=5, lease_seconds=1)
            self.assertEqual(recovered["completed"], 8)
            self.assertEqual(recovered["attempts"], 13)


if __name__ == "__main__":
    unittest.main()
