import json
from pathlib import Path
import tempfile
import unittest

import salt
import salt_concurrent as runtime
from salt_errors import InvalidWorkload


class Validation(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "job.slt"
        self.db = self.path.with_suffix(".db")

    def reject(self, payload):
        self.path.write_bytes(payload)
        for fn in (salt.execute, runtime.orchestrate):
            with self.assertRaises(InvalidWorkload):
                fn(self.path, self.db)
        self.assertFalse(self.db.exists())

    def test_non_object(self):
        self.reject(b'[]')

    def test_invalid_encoding(self):
        self.reject(bytes([255]))

    def test_missing_operation(self):
        self.reject(b'{"version":1,"items":[]}')

    def test_duplicate_operation(self):
        self.reject(b'{"version":1,"items":[],"operation":"foo","operation":"sha256"}')

    def test_boolean_version(self):
        self.reject(b'{"version":true,"operation":"sha256","items":[]}')

    def test_float_version(self):
        self.reject(b'{"version":1.0,"operation":"sha256","items":[]}')

    def test_non_string_operation(self):
        self.reject(b'{"version":1,"operation":[],"items":[]}')

    def test_non_string_item(self):
        self.reject(b'{"version":1,"operation":"sha256","items":[{}]}')

    def test_unpaired_surrogate(self):
        self.reject(br'{"version":1,"operation":"sha256","items":["\ud800"]}')

    def test_nesting(self):
        self.reject(b'[' * 2000 + b']' * 2000)

    def test_nonfinite_metadata(self):
        for value in (b'NaN', b'Infinity', b'1e500'):
            self.reject(b'{"version":1,"operation":"sha256","items":[],"m":' + value + b'}')

    def test_valid_metadata(self):
        data = dict(version=1, operation="sha256", items=[], project="SALT")
        self.path.write_text(json.dumps(data))
        self.assertEqual(salt.load_job(self.path), data)

    def test_bad_worker_timings(self):
        for field in ("lease_seconds", "work_delay", "poll_seconds", "idle_timeout",
                      "heartbeat_interval"):
            for value in (float("nan"), float("inf"), -1, True, 86401):
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    runtime.run_worker(self.db, "unused", **{field: value})
        self.assertFalse(self.db.exists())

    def test_bad_supervisor_timings(self):
        for field in ("lease_seconds", "idle_timeout", "poll_seconds", "work_delay"):
            with self.assertRaises(ValueError):
                runtime.orchestrate(self.path, self.db, **{field: float("nan")})

    def test_bad_counts(self):
        for field in ("workers", "max_workers", "max_restarts", "max_task_attempts", "batch_size"):
            for value in (True, 1.5, -1):
                with self.assertRaises(ValueError):
                    runtime.orchestrate(self.path, self.db, **{field: value})

    def test_bad_serial_settings(self):
        for field in ("batch_size", "max_items", "crash_after", "max_replay"):
            with self.assertRaises(ValueError):
                salt.execute(self.path, self.db, **{field: True})

    def test_nonfinite_latency(self):
        with self.assertRaises(ValueError):
            salt.execute(self.path, self.db, target_checkpoint_ms=float("nan"))

    def test_resource_ceilings(self):
        for settings in (dict(workers=33), dict(max_workers=33), dict(max_restarts=101),
                         dict(batch_size=100001)):
            with self.assertRaises(ValueError):
                runtime.orchestrate(self.path, self.db, **settings)

    def test_claim_nan(self):
        with self.assertRaises(ValueError):
            runtime.claim(None, "job", "owner", float("nan"))

    def test_renew_infinite(self):
        with self.assertRaises(ValueError):
            runtime.renew_batch(None, "job", "owner", [], float("inf"))
