"""Package and source compatibility contracts."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import salt
import salt_concurrent
import salt_errors
import salt_validation
import worker_tuning
import salt_runtime
from salt_runtime.compute import worker_tuning as tuning
from salt_runtime.core.operations import REGISTRY, identity, resolve


ROOT = Path(__file__).resolve().parents[1]


class FoundationTests(unittest.TestCase):
    def test_shared_implementation(self):
        self.assertIs(salt.execute, salt_runtime.execute)
        self.assertIs(salt_concurrent.orchestrate, salt_runtime.orchestrate)
        self.assertIs(salt_validation.load_job, salt_runtime.load_job)
        self.assertIs(salt_errors.InvalidWorkload, salt_runtime.InvalidWorkload)
        self.assertIs(tuning.calibrate, worker_tuning.calibrate)

    def test_read_only_registry(self):
        self.assertEqual(salt_runtime.OPERATIONS, {"uppercase", "sha256"})
        with self.assertRaises(TypeError):
            REGISTRY["custom"] = REGISTRY["uppercase"]

    def test_no_dynamic_resolution(self):
        for name in ("os.system", "eval", "UPPERCASE", None, [], {}):
            with self.assertRaises(salt_runtime.InvalidWorkload):
                resolve(name)

    def test_size_contract(self):
        for op in REGISTRY.values():
            for value in ("", "Acornhoek", "ß", "ﬃ", "🚀"):
                self.assertEqual(op.output_bytes(value), len(op.apply(value).encode()))

    def test_legacy_fingerprint(self):
        job = salt_runtime.load_job(ROOT / "examples/hello.slt")
        self.assertEqual(identity(job),
                         "9c4ac8022119ccf46c89e8889aa9525eb4c3d12912130bfa8fc061c2982a0e37")
        job["metadata"] = {"name": "é"}
        self.assertEqual(identity(job), hashlib.sha256(json.dumps(job, sort_keys=True).encode()).hexdigest())

    def test_both_paths(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.slt"
            db = path.with_suffix(".db")
            items = ["ß", "Acornhoek", ""]
            for name in REGISTRY:
                path.write_text(json.dumps(dict(version=1, operation=name, items=items)))
                expected = ([s.upper() for s in items] if name == "uppercase" else
                            [hashlib.sha256(s.encode()).hexdigest() for s in items])
                self.assertEqual(salt.execute(path, db)["results"], expected)
                self.assertEqual(salt_runtime.execute(path, db)["newly_processed"], 0)
                self.assertEqual(salt_runtime.orchestrate(path, db, workers=1)["results"], expected)
                resumed = salt_concurrent.orchestrate(path, db)
                self.assertEqual(resumed["telemetry"]["attempts"], 0)

    def test_legacy_cli_from_other_directory(self):
        with tempfile.TemporaryDirectory() as folder:
            for script, args in [("salt.py", []), ("salt_concurrent.py", ["run"])]:
                out = subprocess.check_output([sys.executable, str(ROOT / script), *args,
                                               str(ROOT / "examples/hello.slt")], cwd=folder,
                                              timeout=30)
                self.assertEqual(json.loads(out)["completed"], 3)
