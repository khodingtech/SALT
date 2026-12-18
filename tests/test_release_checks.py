"""Release checks use disposable files and real process boundaries."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest

import benchmark_reliability
import salt
import salt_concurrent as concurrent


ROOT = Path(__file__).resolve().parents[1]


class ReleaseChecks(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.job = Path(folder.name) / "job.slt"
        self.db = self.job.with_suffix(".db")
        self.job.write_text(json.dumps(dict(version=1, operation="uppercase", items=["a", "b"])))

    def test_exit_during_uncommitted_transaction(self):
        script = """
import salt, sqlite3, os, sys
original = sqlite3.connect
class Stop(sqlite3.Connection):
    def commit(self):
        if self.in_transaction and self.total_changes == 2:
            os._exit(81)
        super().commit()
sqlite3.connect = lambda path: original(path, factory=Stop)
salt.execute(sys.argv[1], sys.argv[2])
"""
        result = subprocess.run([sys.executable, "-c", script, str(self.job), str(self.db)],
                                cwd=ROOT, timeout=30)
        self.assertEqual(result.returncode, 81)
        recovered = salt.execute(self.job, self.db)
        self.assertEqual(recovered["newly_processed"], 1)
        self.assertEqual(recovered["results"], ["A", "B"])

    def test_external_termination(self):
        key, _ = concurrent.initialize(self.job, self.db)
        with subprocess.Popen([sys.executable, str(ROOT / "salt_concurrent.py"), "worker",
                               "--job", key, "--db", str(self.db), "--work-delay", "15",
                               "--lease-seconds", "1", "--heartbeat-interval", ".2"]) as child:
            try:
                deadline = time.monotonic() + 10
                with closing(concurrent.connect(self.db)) as conn:
                    while not concurrent.stats(conn, key)["claimed"]:
                        self.assertIsNone(child.poll())
                        self.assertLess(time.monotonic(), deadline)
                        time.sleep(.02)
            finally:
                if child.poll() is None:
                    child.kill()
                child.wait(timeout=10)
        report = concurrent.orchestrate(self.job, self.db, workers=1, max_task_attempts=2)
        self.assertEqual(report["attempts"], 3)
        self.assertEqual(report["results"], ["A", "B"])

    def test_benchmark_smoke(self):
        output = benchmark_reliability.benchmark(None, rounds=1, size=3, cases=["fixed"])
        self.assertEqual(output["cases"]["fixed"]["current"]["failures"], 0)

    def test_quoted_delimiters(self):
        item = ('["\\,]' * 100)
        self.job.write_text(json.dumps(dict(version=1, operation="uppercase", items=[item])))
        self.assertEqual(salt.load_job(self.job)["items"], [item])

    def test_nested_metadata(self):
        self.job.write_text('{"version":1,"operation":"uppercase","items":[],"a":'
                            + '[' * 65 + '0' + ']' * 65 + '}')
        with self.assertRaisesRegex(ValueError, "structure"):
            salt.load_job(self.job)

    def test_snapshot_schema(self):
        concurrent.orchestrate(self.job, self.db, workers=1)
        with closing(sqlite3.connect(self.db)) as conn:
            self.assertEqual([row[1] for row in conn.execute("PRAGMA table_info(tasks)")],
                             ["job", "idx", "input", "operation", "status", "owner",
                              "token", "lease_until", "result", "attempts"])

    def test_backup_restoration(self):
        snapshot = self.db.with_suffix(".backup")
        restored = self.db.with_suffix(".restored")
        salt.execute(self.job, self.db, max_items=1)
        with closing(sqlite3.connect(self.db)) as source, closing(sqlite3.connect(snapshot)) as backup:
            source.backup(backup)
        with closing(sqlite3.connect(snapshot)) as backup, closing(sqlite3.connect(restored)) as db:
            backup.backup(db)
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        output = salt.execute(self.job, restored)
        self.assertEqual(output["newly_processed"], 1)
        self.assertEqual(output["results"], ["A", "B"])

    def _remove_interrupted_db(self):
        # A surviving worker commits before closing its SQLite connection.
        # Windows disallows unlink during that short interval. Fail on leaks.
        deadline = time.monotonic() + 5
        while True:
            try:
                self.db.unlink(missing_ok=True)
                return
            except PermissionError as exc:
                if getattr(exc, "winerror", None) != 32 or time.monotonic() >= deadline:
                    raise
                time.sleep(.05)

    def test_supervisor_interruption(self):
        if sys.platform == "win32":
            self.addCleanup(self._remove_interrupted_db)
        key, _ = concurrent.initialize(self.job, self.db)
        with subprocess.Popen([sys.executable, str(ROOT / "salt_concurrent.py"), "run",
                               str(self.job), "--db", str(self.db), "--workers", "1",
                               "--work-delay", ".5", "--lease-seconds", "2"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as parent:
            try:
                deadline = time.monotonic() + 15
                with closing(concurrent.connect(self.db)) as conn:
                    while not concurrent.stats(conn, key)["claimed"]:
                        self.assertIsNone(parent.poll())
                        self.assertLess(time.monotonic(), deadline)
                        time.sleep(.02)
            finally:
                if parent.poll() is None:
                    parent.kill()
                parent.wait(timeout=10)
        # A surviving worker may finish. Give it time to close its database.
        with closing(concurrent.connect(self.db)) as conn:
            deadline = time.monotonic() + 5
            while concurrent.stats(conn, key)["completed"] < 2 and time.monotonic() < deadline:
                time.sleep(.05)
        r = concurrent.orchestrate(self.job, self.db, workers=1)
        self.assertEqual(r["results"], ["A", "B"])
        self.assertEqual(r["completed"], 2)
