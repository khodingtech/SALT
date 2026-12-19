"""Resume must reject malformed state before it can report success."""
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest

import salt
import salt_concurrent
from salt_runtime import ExecutionError

JOB = Path(__file__).resolve().parents[1] / "examples/hello.slt"


class CheckpointIntegrity(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / "state.db"

    def change(self, sql):
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute(sql)

    def serial_error(self, sql):
        salt.execute(JOB, self.db, max_items=1)
        self.change(sql)
        with self.assertRaises(ExecutionError) as caught:
            salt.execute(JOB, self.db)
        self.assertEqual(caught.exception.code, "invalid_state")
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM results").fetchone()[0], 1)

    def test_serial_null(self):
        self.serial_error("UPDATE results SET result=NULL")

    def test_serial_out_of_range(self):
        self.serial_error("UPDATE results SET idx=999")

    def test_serial_missing_index(self):
        self.serial_error("UPDATE results SET idx=NULL")

    def concurrent_error(self, sql):
        salt_concurrent.initialize(JOB, self.db)
        self.change(sql)
        with self.assertRaises(ExecutionError) as caught:
            salt_concurrent.orchestrate(JOB, self.db, workers=1)
        self.assertEqual(caught.exception.code, "invalid_state")
        self.assertNotIn("private", str(caught.exception))

    def test_missing_output(self):
        self.concurrent_error("UPDATE tasks SET status='done', attempts=1")

    def test_input_mismatch(self):
        self.concurrent_error("UPDATE tasks SET input='private'")

    def test_wrong_supported_operation(self):
        self.concurrent_error("UPDATE tasks SET operation='sha256'")

    def test_invalid_attempt_count(self):
        self.concurrent_error("UPDATE tasks SET attempts=-1")

    def test_invalid_index(self):
        self.concurrent_error("UPDATE tasks SET idx=-1 WHERE idx=0")
