import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from salt_errors import cli_error, ExecutionError


class Errors(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "secret.slt"
        self.db = self.path.with_suffix(".db")

    def invoke(self, *args):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run([sys.executable, str(root / "salt_concurrent.py"),
                                 "run", str(self.path), "--db", str(self.db), *args],
                                capture_output=True, text=True, timeout=30)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertNotIn("secret", result.stderr.lower())
        self.assertLess(len(result.stderr), 512)
        return json.loads(result.stderr)

    def test_invalid_workload(self):
        self.path.write_text("secret")
        self.assertEqual(self.invoke()["error"], "invalid_workload")

    def test_invalid_config(self):
        self.assertEqual(self.invoke("--lease-seconds", "nan")["error"], "invalid_configuration")

    def test_failure_redacted(self):
        self.path.write_text(json.dumps(dict(version=1, operation="uppercase", items=["secret"])))
        err = self.invoke("--workers", "1", "--inject-first-worker-crash", "--max-restarts", "0")
        self.assertEqual(err["error"], "worker_failure")

    def test_storage_redacted(self):
        self.assertNotIn("secret", cli_error(OSError("secret")))

    def test_error_counts(self):
        error = ExecutionError("retry_exhausted", "retry limit", attempts=3)
        self.assertEqual(json.loads(cli_error(error))["attempts"], 3)
