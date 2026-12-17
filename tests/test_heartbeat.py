"""SALT v0.4.2 lease-renewal and process supervision regression tests."""
from contextlib import closing
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

from salt_concurrent import (connect, initialize, claim_batch, renew_batch,
                             finish_batch, orchestrate, results)


class HeartbeatTests(unittest.TestCase):
    def make_job(self, folder, count=6):
        path = Path(folder) / "heartbeat.slt"
        path.write_text(json.dumps({"version": 1, "operation": "uppercase",
                                    "items": [f"item-{i}" for i in range(count)]}),
                        encoding="utf-8")
        return path

    def test_long_batch_renews_without_replay(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.make_job(folder)
            db = Path(folder) / "long.db"
            report = orchestrate(path, db, workers=2, batch_size=3,
                                 lease_seconds=0.4, heartbeat_interval=0.1,
                                 work_delay=0.2, poll_seconds=0.02)
            self.assertEqual(report["completed"], 6)
            self.assertEqual(report["attempts"], 6)
            self.assertEqual(report["results"], [f"ITEM-{i}" for i in range(6)])

    def test_renewal_cannot_resurrect_expired_claim(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.make_job(folder, 1)
            db = Path(folder) / "expired.db"
            key, _ = initialize(path, db)
            with closing(connect(db)) as conn:
                batch = claim_batch(conn, key, "old", 0.15, 1)
                time.sleep(0.2)
                self.assertEqual(renew_batch(conn, key, "old", batch, 1), 0)
                newer = claim_batch(conn, key, "new", 2, 1)
                self.assertEqual(renew_batch(conn, key, "old", batch, 1), 0)
                self.assertEqual(finish_batch(conn, key, "old",
                                 [(batch[0][0], batch[0][3], "BAD")]), 0)
                self.assertEqual(finish_batch(conn, key, "new",
                                 [(newer[0][0], newer[0][3], "ITEM-0")]), 1)

    def test_crashed_heartbeat_worker_recovery(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.make_job(folder, 5)
            db = Path(folder) / "crashed.db"
            key, _ = initialize(path, db)
            script = Path(__file__).resolve().parents[1] / "salt_concurrent.py"
            crashed = subprocess.run(
                [sys.executable, str(script), "worker", "--db", str(db),
                 "--job", key, "--batch-size", "3", "--lease-seconds", "0.3",
                 "--heartbeat-interval", "0.1", "--crash-after-claim"],
                capture_output=True, text=True)
            self.assertEqual(crashed.returncode, 77, crashed.stderr)
            time.sleep(0.4)
            report = orchestrate(path, db, workers=2, batch_size=3,
                                 lease_seconds=1, heartbeat_interval=0.2)
            self.assertEqual(report["completed"], 5)
            self.assertEqual(report["attempts"], 8)

    def test_invalid_heartbeat_configuration(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.make_job(folder)
            with self.assertRaises(ValueError):
                orchestrate(path, Path(folder) / "invalid.db", workers=1,
                            lease_seconds=1, heartbeat_interval=1)


if __name__ == "__main__":
    unittest.main()
