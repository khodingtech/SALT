"""SALT v0.4.4 bounded recovery and safety regression tests."""
import json
from pathlib import Path
import tempfile
import unittest

from salt_concurrent import orchestrate


class RecoveryTests(unittest.TestCase):
    def make_job(self, folder):
        path = Path(folder) / "recovery.slt"
        path.write_text(json.dumps({"version": 1, "operation": "uppercase",
                                    "items": ["one", "two", "three", "four"]}),
                        encoding="utf-8")
        return path

    def test_heartbeat_completes_long_batch(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.make_job(folder)
            report = orchestrate(path, Path(folder) / "ok.db", workers=2,
                                 batch_size=2, lease_seconds=0.3,
                                 heartbeat_interval=0.06, work_delay=0.2)
            self.assertEqual(report["completed"], 4)
            self.assertEqual(report["replay_attempts"], 0)

    def test_reject_impossible_lease_without_heartbeat(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.make_job(folder)
            with self.assertRaisesRegex(ValueError, "exceeds lease"):
                orchestrate(path, Path(folder) / "bad.db", workers=2,
                            batch_size=2, lease_seconds=0.3, work_delay=0.2)

    def test_reject_invalid_recovery_limits(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.make_job(folder)
            with self.assertRaises(ValueError):
                orchestrate(path, Path(folder) / "bad.db", max_restarts=-1)
            with self.assertRaises(ValueError):
                orchestrate(path, Path(folder) / "bad.db", max_task_attempts=0)


if __name__ == "__main__":
    unittest.main()
