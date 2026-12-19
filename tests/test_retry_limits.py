from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import salt_concurrent as s
from salt_errors import ExecutionError


class RetryTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "retry.slt"
        self.db = self.path.with_suffix(".db")
        self.path.write_text(json.dumps(dict(version=1, operation="uppercase", items=["private"])))
        self.job, _ = s.initialize(self.path, self.db)
        self.conn = s.connect(self.db)
        self.addCleanup(self.conn.close)

    def test_exited_worker_pipes_closed_on_supervisor_error(self):
        with patch.object(s.subprocess, "Popen") as spawn, \
                patch.object(s, "stats", side_effect=RuntimeError("interrupted")):
            worker = spawn.return_value
            worker.poll.side_effect = [None, 0]
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                s.orchestrate(self.path, self.db, workers=1)
            worker.kill.assert_not_called()
            worker.communicate.assert_called_once_with()

    def test_competing_last_claim(self):
        barrier = threading.Barrier(4)
        def acquire(n):
            with closing(s.connect(self.db)) as db:
                barrier.wait(timeout=10)
                return s.claim(db, self.job, str(n), 10, max_task_attempts=1)
        with ThreadPoolExecutor(4) as pool:
            claims = list(pool.map(acquire, range(4)))
        self.assertEqual(sum(x is not None for x in claims), 1)
        self.assertEqual(s.results(self.db, self.job)["attempts"], 1)

    def expire(self):
        self.conn.execute("UPDATE tasks SET lease_until=0")

    def test_expired_budget(self):
        s.claim(self.conn, self.job, "a", 10)
        self.expire()
        for policy in s.SCHEDULES:
            self.assertEqual(s.claim_batch(self.conn, self.job, "b", 2, 2, policy, 1), [])
        with self.assertRaisesRegex(ExecutionError, "retry limit"):
            s.orchestrate(self.path, self.db, max_task_attempts=1)

    def test_limit_increase_recovers(self):
        s.claim(self.conn, self.job, "a", 10)
        self.expire()
        result = s.orchestrate(self.path, self.db, workers=1, max_task_attempts=2)
        self.assertEqual(result["attempts"], 2)

    def test_live_final_attempt(self):
        idx, _, _, token = s.claim(self.conn, self.job, "a", 10, 1)
        s.check_queue(self.conn, self.job, 1)
        self.assertTrue(s.finish(self.conn, self.job, idx, "a", token, "PRIVATE"))

    def test_completed_history(self):
        self.conn.execute("UPDATE tasks SET status='done', attempts=9, result='PRIVATE'")
        output = s.orchestrate(self.path, self.db, workers=1, max_task_attempts=1)
        self.assertEqual(output["results"], ["PRIVATE"])
        self.assertEqual(output["telemetry"]["attempts"], 0)

    def test_crashed_final_attempt(self):
        with self.assertRaises(ExecutionError) as err:
            s.orchestrate(self.path, self.db, workers=1, lease_seconds=.5,
                          max_task_attempts=1, inject_first_worker_crash=True)
        self.assertEqual(err.exception.code, "retry_exhausted")
        self.assertEqual(s.results(self.db, self.job)["attempts"], 1)

    def test_standalone_worker(self):
        self.conn.execute("UPDATE tasks SET attempts=1")
        with self.assertRaises(ExecutionError):
            s.run_worker(self.db, self.job, max_task_attempts=1)

    def test_stored_operation(self):
        self.conn.execute("UPDATE tasks SET operation='other'")
        with self.assertRaises(ExecutionError):
            s.claim(self.conn, self.job, "a", 10)
        self.assertEqual(s.results(self.db, self.job)["attempts"], 0)
