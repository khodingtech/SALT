import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from salt_concurrent import orchestrate
from worker_tuning import select


class TuningTests(unittest.TestCase):
    def test_margin_and_exclusions(self):
        trials = [dict(workers=1, rate=100), dict(workers=2, rate=109),
                  dict(workers=4, rate=300, excluded="contention")]
        self.assertEqual(select(trials), 1)
        trials[1]["rate"] = 120
        self.assertEqual(select(trials), 2)
        self.assertEqual(select([]), 1)

    def test_invalid_limit(self):
        with self.assertRaises(ValueError):
            orchestrate("unused", "unused", workers="auto", max_workers=0)

    @patch("worker_tuning.os.cpu_count", return_value=4)
    def test_isolation_and_resume(self, cpu):
        with tempfile.TemporaryDirectory() as folder:
            job = Path(folder) / "job.slt"
            db = job.with_suffix(".db")
            items = [f"task-{i}" for i in range(40)]
            job.write_text(json.dumps(dict(version=1, operation="uppercase", items=items)))
            report = orchestrate(job, db, workers="auto", max_workers=2, adaptive=True)
            t = report["worker_tuning"]
            self.assertEqual([r["workers"] for r in t["trials"]], [1, 2])
            self.assertEqual(report["workers"], t["selected"])
            self.assertEqual(report["attempts"], 40)
            self.assertEqual(report["results"], [i.upper() for i in items])
            self.assertGreaterEqual(report["elapsed_seconds"], t["seconds"])
            self.assertEqual(set(Path(folder).iterdir()), {job, db})
            resumed = orchestrate(job, db, workers="auto")
            self.assertEqual(resumed["worker_tuning"]["trials"], [])
            self.assertEqual(resumed["telemetry"]["attempts"], 0)

    def test_capped_recovery(self):
        with tempfile.TemporaryDirectory() as folder:
            report = orchestrate(Path(__file__).resolve().parents[1] / "examples/hello.slt",
                                 Path(folder) / "job.db", workers="auto", max_workers=1,
                                 lease_seconds=.5, inject_first_worker_crash=True)
            self.assertEqual(report["workers"], 1)
            self.assertEqual(report["worker_restarts"], 1)
            self.assertEqual(report["completed"], 3)
