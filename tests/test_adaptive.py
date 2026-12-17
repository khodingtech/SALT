"""SALT v0.3.2 adaptive checkpoint regression tests."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from salt import execute


class AdaptiveTests(unittest.TestCase):
    def make_job(self, root):
        job = Path(root) / "job.slt"
        job.write_text(json.dumps({"version": 1, "operation": "uppercase",
                                   "items": [f"item-{i}" for i in range(20)]}), encoding="utf-8")
        return job

    def test_adaptive_completes_and_resumes(self):
        with tempfile.TemporaryDirectory() as root:
            job = self.make_job(root)
            db = Path(root) / "state.db"
            first = execute(job, db, adaptive=True, max_replay=4, batch_size=1)
            self.assertEqual(first["completed"], 20)
            self.assertEqual(first["telemetry"]["max_uncommitted_items"], 4)
            self.assertLessEqual(first["telemetry"]["final_batch_size"], 5)
            second = execute(job, db, adaptive=True, max_replay=4)
            self.assertEqual(second["newly_processed"], 0)
            self.assertEqual(first["results"], second["results"])

    def test_zero_replay_budget_commits_every_item(self):
        with tempfile.TemporaryDirectory() as root:
            job = self.make_job(root)
            db = Path(root) / "crash.db"
            script = Path(__file__).resolve().parents[1] / "salt.py"
            result = subprocess.run([sys.executable, str(script), str(job),
                                     "--db", str(db), "--adaptive", "--max-replay", "0",
                                     "--crash-after", "7"], capture_output=True, text=True)
            self.assertEqual(result.returncode, 77, result.stderr)
            with closing(sqlite3.connect(db)) as conn:
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM results").fetchone()[0], 7)
            recovered = execute(job, db, adaptive=True, max_replay=0)
            self.assertEqual(recovered["newly_processed"], 13)

    def test_adaptive_crash_replay_is_bounded(self):
        with tempfile.TemporaryDirectory() as root:
            job = self.make_job(root)
            db = Path(root) / "crash.db"
            script = Path(__file__).resolve().parents[1] / "salt.py"
            result = subprocess.run([sys.executable, str(script), str(job),
                                     "--db", str(db), "--adaptive", "--max-replay", "4",
                                     "--crash-after", "13"], capture_output=True, text=True)
            self.assertEqual(result.returncode, 77, result.stderr)
            with closing(sqlite3.connect(db)) as conn:
                committed = conn.execute("SELECT COUNT(*) FROM results").fetchone()[0]
            self.assertLessEqual(13 - committed, 4)
            self.assertEqual(execute(job, db, adaptive=True, max_replay=4)["completed"], 20)

    def test_invalid_limits(self):
        with tempfile.TemporaryDirectory() as root:
            job = self.make_job(root)
            with self.assertRaises(ValueError):
                execute(job, Path(root) / "bad.db", adaptive=True, max_replay=-1)
            with self.assertRaises(ValueError):
                execute(job, Path(root) / "bad.db", adaptive=True, target_checkpoint_ms=0)


if __name__ == "__main__":
    unittest.main()
