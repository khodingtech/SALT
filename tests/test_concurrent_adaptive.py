import json
from pathlib import Path
import tempfile
import unittest

from salt_concurrent import next_batch_size, orchestrate


class ControllerTests(unittest.TestCase):
    def test_lease_thresholds(self):
        for count, elapsed, unsafe, expected in [
            (4, .25, False, 6), (4, .4, False, 4), (4, .51, False, 2),
            (2, .01, False, 4), (4, .01, True, 1)
        ]:
            self.assertEqual(next_batch_size(4, 6, count, elapsed, 1, unsafe), expected)

    def test_growth_and_resume(self):
        with tempfile.TemporaryDirectory() as root:
            job = Path(root) / "job.slt"
            db = Path(root) / "state.db"
            items = [str(i) for i in range(20)]
            job.write_text(json.dumps(dict(version=1, operation="uppercase", items=items)))
            report = orchestrate(job, db, workers=1, adaptive=True, batch_size=5)
            self.assertEqual(report["results"], items)
            worker = report["telemetry"]["workers"][0]
            self.assertEqual(worker["peak_claim_size"], 5)
            self.assertEqual(worker["batch_increases"], 3)
            resumed = orchestrate(job, db, workers=1, adaptive=True)
            self.assertEqual(resumed["telemetry"]["attempts"], 0)

    def test_recovery(self):
        with tempfile.TemporaryDirectory() as root:
            report = orchestrate(Path(__file__).resolve().parents[1] / "examples/hello.slt",
                                 Path(root) / "job.db", workers=1, adaptive=True,
                                 lease_seconds=.6, heartbeat_interval=.1,
                                 inject_first_worker_crash=True)
            self.assertEqual(report["completed"], 3)
            self.assertEqual(report["replay_attempts"], 1)
            self.assertEqual(report["worker_restarts"], 1)

    def test_impossible_single_task(self):
        with self.assertRaisesRegex(ValueError, "single task"):
            orchestrate("unused", "unused", adaptive=True, lease_seconds=1, work_delay=1)
