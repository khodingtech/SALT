import json
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from salt_concurrent import balanced_rows, claim_batch, connect, initialize, orchestrate


class SchedulingTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.job = Path(folder.name) / "mixed.slt"
        self.db = self.job.with_suffix(".db")
        self.items = ["four", "abc", "🚀🚀", "ß", "", "second"]
        self.job.write_text(json.dumps(dict(version=1, operation="uppercase", items=self.items)))

    def test_pairs_and_lease_fencing(self):
        key, _ = initialize(self.job, self.db)
        with closing(connect(self.db)) as db:
            first = claim_batch(db, key, "a", 30, 2, "balanced")
            self.assertEqual([r[0] for r in first], [2, 4])
            second = claim_batch(db, key, "b", 30, 2, "balanced")
            self.assertEqual([r[0] for r in second], [5, 3])

    def test_equal_sizes_keep_order(self):
        rows = [(i, "a") for i in range(10)]
        self.assertEqual(balanced_rows(rows, 5), rows[:5])

    def test_crash_restart_and_resume(self):
        report = orchestrate(self.job, self.db, schedule="balanced", workers=1,
                             lease_seconds=.5, heartbeat_interval=.1, batch_size=2,
                             inject_first_worker_crash=True)
        self.assertEqual(report["results"], [s.upper() for s in self.items])
        self.assertEqual(report["replay_attempts"], 2)
        resumed = orchestrate(self.job, self.db, workers="auto", adaptive=True,
                               schedule="balanced")
        self.assertEqual(resumed["telemetry"]["attempts"], 0)

    def test_shortcut_and_adaptive(self):
        report = orchestrate(self.job, self.db, schedule="balanced", adaptive=True,
                             workers="auto")
        self.assertEqual(report["worker_tuning"]["trials"], [])
        self.assertEqual(report["workers"], 1)
        self.assertEqual(report["results"], [s.upper() for s in self.items])

    @patch("worker_tuning.os.cpu_count", return_value=2)
    def test_delayed_calibration_keeps_sample(self, cpu):
        self.job.write_text(json.dumps(dict(version=1, operation="uppercase",
                                            items=self.items * 20)))
        report = orchestrate(self.job, self.db, schedule="balanced", workers="auto",
                             work_delay=.001, batch_size=4)
        self.assertEqual(report["worker_tuning"]["sample_size"], 30)
        self.assertEqual(report["attempts"], 120)

    def test_invalid_policy(self):
        with self.assertRaises(ValueError):
            orchestrate(self.job, self.db, schedule="unknown")
        self.assertFalse(self.db.exists())
