from contextlib import closing
import json
from pathlib import Path
import tempfile
import unittest

import salt_concurrent as s
from salt_errors import ExecutionError


class SupervisorTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "job.slt"
        self.db = self.path.with_suffix(".db")
        self.path.write_text(json.dumps(dict(version=1, operation="uppercase", items=["one"])))

    def test_waiting_peer(self):
        r = s.orchestrate(self.path, self.db, workers=2, idle_timeout=.08,
                          lease_seconds=2, heartbeat_interval=.1, work_delay=.6,
                          max_restarts=0, max_task_attempts=1)
        self.assertEqual(r["worker_failures"], [])
        self.assertEqual(r["results"], ["ONE"])

    def test_crash_wait_longer_than_idle(self):
        # Keep the abandoned lease longer than idle and leave time for
        # the replacement to commit on slow Windows CI without a heartbeat.
        r = s.orchestrate(self.path, self.db, workers=1, idle_timeout=.05,
                          lease_seconds=5, max_restarts=1, inject_first_worker_crash=True)
        self.assertEqual(r["worker_restarts"], 1)
        self.assertEqual(r["attempts"], 2)
        self.assertEqual(r["results"], ["ONE"])

    def test_null_lease(self):
        s.initialize(self.path, self.db)
        with closing(s.connect(self.db)) as db:
            db.execute("UPDATE tasks SET status='claimed', attempts=1")
        with self.assertRaisesRegex(ExecutionError, "lease"):
            s.orchestrate(self.path, self.db)

    def test_broken_status(self):
        s.initialize(self.path, self.db)
        with closing(s.connect(self.db)) as db:
            db.execute("UPDATE tasks SET status='broken'")
        with self.assertRaisesRegex(ExecutionError, "invalid task"):
            s.orchestrate(self.path, self.db)

    def test_empty(self):
        self.path.write_text(json.dumps(dict(version=1, operation="sha256", items=[])))
        self.assertEqual(s.orchestrate(self.path, self.db, workers=1)["results"], [])

    def test_repeated_submission(self):
        first = s.orchestrate(self.path, self.db, workers=1)
        second = s.orchestrate(self.path, self.db, workers=1, schedule="balanced")
        self.assertEqual(first["job"], second["job"])
        self.assertEqual(second["attempts"], 1)
