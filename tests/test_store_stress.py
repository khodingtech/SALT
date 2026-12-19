from pathlib import Path
import tempfile
import unittest

from benchmark_store_stress import audit, drain, workload
import salt
from salt_runtime.store import Store


class StoreStressChecks(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        job = Path(temp.name) / "work.slt"
        self.expected = workload(job, 1001)
        self.store = Store(job.with_suffix(".db"), compact=True)
        self.report = salt.execute(job, self.store.path, batch_size=256)

    def test_page_boundary(self):
        seen = set()
        self.assertEqual(drain(self.store, seen), 1000)
        self.assertEqual(drain(self.store, seen), 1)
        self.assertEqual(drain(self.store, seen), 0)
        audit(self.store, self.report, self.expected, seen)

    def test_detect_missing_delivery(self):
        with self.assertRaisesRegex(RuntimeError, "delivery mismatch"):
            audit(self.store, self.report, self.expected, set())

    def test_detect_wrong_execution(self):
        with self.assertRaisesRegex(RuntimeError, "execution mismatch"):
            audit(self.store, dict(self.report, execution_id="other"), self.expected)

    def test_duplicate_delivery_fails_before_ack(self):
        seen = {self.store.events(limit=1)[0]["event_id"]}
        with self.assertRaisesRegex(RuntimeError, "duplicate delivery"):
            drain(self.store, seen)
        self.assertEqual(len(self.store.events(pending=True, limit=1000)), 1000)
