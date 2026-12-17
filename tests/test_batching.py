"""v0.3.1 checkpoint and crash regressions."""
import json
from contextlib import closing
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from benchmark_batches import benchmark_batches, durable_baseline
from salt import execute


class BatchTests(unittest.TestCase):
    def make_job(self, folder, count=12):
        path = Path(folder) / "job.slt"
        path.write_text(json.dumps({"version": 1, "operation": "uppercase",
                                    "items": [f"item-{i}" for i in range(count)]}), encoding="utf-8")
        return path

    def test_batch_sizes_resume_and_no_duplicates(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.make_job(folder)
            for size in (1, 10, 50, 100):
                db = Path(folder) / f"batch-{size}.db"
                first = execute(path, db, max_items=7, batch_size=size)
                self.assertEqual(first["completed"], 7)
                self.assertEqual(first["newly_processed"], 7)
                resumed = execute(path, db, batch_size=size)
                self.assertEqual(resumed["completed"], 12)
                self.assertEqual(resumed["newly_processed"], 5)
                self.assertEqual(execute(path, db, batch_size=size)["newly_processed"], 0)

    def test_crash_before_checkpoint_loses_only_pending_batch(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.make_job(folder)
            script = Path(__file__).resolve().parents[1] / "salt.py"
            for size, crash_at, expected_committed in ((1, 3, 3), (10, 13, 10), (50, 13, 0), (100, 13, 0)):
                # 12 items only: use a 12-item crash trigger for each size.
                crash_at = min(crash_at, 12)
                expected_committed = (crash_at // size) * size
                db = Path(folder) / f"crash-{size}.db"
                result = subprocess.run([sys.executable, str(script), str(path),
                                         "--db", str(db), "--batch-size", str(size),
                                         "--crash-after", str(crash_at)],
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 77, result.stderr)
                with closing(sqlite3.connect(db)) as conn:
                    committed = conn.execute("SELECT COUNT(*) FROM results").fetchone()[0]
                self.assertEqual(committed, expected_committed)
                recovered = execute(path, db, batch_size=size)
                self.assertEqual(recovered["newly_processed"], 12 - expected_committed)
                self.assertEqual(recovered["completed"], 12)
                self.assertEqual(execute(path, db, batch_size=size)["newly_processed"], 0)

    def test_durable_baseline_and_benchmark(self):
        with tempfile.TemporaryDirectory() as folder:
            values = ["alpha", "beta"]
            result = durable_baseline(values, "uppercase", Path(folder) / "baseline.db", batch_size=10)
            self.assertEqual(result, ["ALPHA", "BETA"])
        report = benchmark_batches(3, "sha256", 1, (1, 10))
        self.assertIn("durable_baseline", report["1"])
        self.assertIn("salt_fresh", report["10"])

    def test_invalid_batch_size(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(ValueError):
                execute(self.make_job(folder), Path(folder) / "bad.db", batch_size=0)


if __name__ == "__main__":
    unittest.main()
