import json
import tempfile
import unittest
from pathlib import Path

from salt_concurrent import orchestrate


class TelemetryTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.job = Path(folder.name) / "job.slt"
        self.db = self.job.with_suffix(".db")
        self.job.write_text(json.dumps(dict(version=1, operation="uppercase",
                                            items=["one", "two", "three"])))

    def test_parallel_and_resume(self):
        report = orchestrate(self.job, self.db, workers=2, work_delay=0.01)
        t = report["telemetry"]
        self.assertEqual(report["results"], ["ONE", "TWO", "THREE"])
        self.assertEqual(t["timed_tasks"], 3)
        self.assertEqual(t["missing_worker_reports"], 0)
        self.assertEqual(len(t["workers"]), 2)
        self.assertGreaterEqual(t["mean_task_latency_ms"], 9)
        self.assertTrue(0 < t["worker_utilization"] <= 1)
        self.assertGreaterEqual(t["sqlite_begins"], 6)
        self.assertGreaterEqual(t["mean_sqlite_begin_ms"], 0)
        self.assertAlmostEqual(t["throughput_tasks_per_second"] *
                               report["elapsed_seconds"], 3, places=3)
        resumed = orchestrate(self.job, self.db)["telemetry"]
        self.assertEqual(resumed["throughput_tasks_per_second"], 0)
        self.assertEqual(resumed["attempts"], 0)
        self.assertEqual(resumed["replay_rate"], 0)
        self.assertIsNone(resumed["mean_task_latency_ms"])

    def test_crash_counts_durable_replays(self):
        t = orchestrate(self.job, self.db, workers=1, batch_size=2,
                        lease_seconds=0.5, inject_first_worker_crash=True)["telemetry"]
        self.assertEqual(t["missing_worker_reports"], 1)
        self.assertEqual(t["newly_completed"], 3)
        self.assertEqual(t["attempts"], 5)
        self.assertEqual(t["replay_rate"], 2 / 5)
