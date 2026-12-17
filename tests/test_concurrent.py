"""SALT v0.4 real-process concurrency and recovery regression tests."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest

from salt_concurrent import connect, initialize, claim, finish, orchestrate, results


class ConcurrentTests(unittest.TestCase):
    def make_job(self, folder, n=24):
        path = Path(folder) / "job.slt"
        path.write_text(json.dumps({"version": 1, "operation": "uppercase",
                                    "items": [f"item-{i}" for i in range(n)]}), encoding="utf-8")
        return path

    def test_parallel_processes_no_duplicates(self):
        with tempfile.TemporaryDirectory() as folder:
            job = self.make_job(folder)
            db = Path(folder) / "parallel.db"
            output = orchestrate(job, db, workers=4, lease_seconds=10)
            self.assertEqual(output["completed"], 24)
            self.assertEqual(output["attempts"], 24)
            self.assertEqual(output["results"], [f"ITEM-{i}" for i in range(24)])
            again = orchestrate(job, db, workers=2)
            self.assertEqual(again["attempts"], 24)

    def test_crashed_claim_is_reassigned(self):
        with tempfile.TemporaryDirectory() as folder:
            job = self.make_job(folder, 4)
            db = Path(folder) / "crash.db"
            key, _ = initialize(job, db)
            script = Path(__file__).resolve().parents[1] / "salt_concurrent.py"
            crashed = subprocess.run(
                [sys.executable, str(script), "worker", "--db", str(db),
                 "--job", key, "--lease-seconds", "0.3", "--crash-after-claim"],
                capture_output=True, text=True)
            self.assertEqual(crashed.returncode, 77, crashed.stderr)
            time.sleep(0.4)
            output = orchestrate(job, db, workers=2, lease_seconds=1)
            self.assertEqual(output["completed"], 4)
            self.assertEqual(output["attempts"], 5)

    def test_fencing_prevents_stale_commit(self):
        with tempfile.TemporaryDirectory() as folder:
            job = self.make_job(folder, 1)
            db = Path(folder) / "fence.db"
            key, _ = initialize(job, db)
            with closing(connect(db)) as connection:
                old = claim(connection, key, "old", 0.15)
                self.assertIsNotNone(old)
                time.sleep(0.2)
                new = claim(connection, key, "new", 2)
                self.assertEqual(new[0], old[0])
                self.assertFalse(finish(connection, key, old[0], "old", old[3], "BAD"))
                self.assertTrue(finish(connection, key, new[0], "new", new[3], "ITEM-0"))
                self.assertEqual(results(db, key)["results"], ["ITEM-0"])

    def test_worker_crash_recovery_without_waiting_forever(self):
        with tempfile.TemporaryDirectory() as folder:
            job = self.make_job(folder, 5)
            db = Path(folder) / "recovery.db"
            output = orchestrate(job, db, workers=3, lease_seconds=1,
                                 poll_seconds=0.02, work_delay=0.01)
            self.assertEqual(output["pending"], 0)
            self.assertEqual(output["claimed"], 0)
            self.assertEqual(output["completed"], 5)


if __name__ == "__main__":
    unittest.main()
