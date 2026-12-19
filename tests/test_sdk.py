import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import salt_sdk as sdk
from salt_runtime import execute, orchestrate

ROOT = Path(__file__).resolve().parents[1]
JOB = ROOT / "examples" / "hello.slt"
FLOW = ROOT / "examples" / "hello.flow.json"


class SDKTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "local state.db"
        self.client = sdk.Client(self.db)

    def command(self, *args):
        return subprocess.run([sys.executable, str(ROOT / "salt_sdk.py"), *args],
                              cwd=self.db.parent, capture_output=True, text=True, timeout=30)

    def test_validate_without_writes(self):
        self.assertEqual(sdk.validate(JOB)["total"], 3)
        self.assertEqual(sdk.validate(FLOW, workflow=True)["waves"][-1], ["digest"])
        self.assertEqual(list(self.db.parent.iterdir()), [])

    def test_legacy_serial_resume(self):
        original = execute(JOB, self.db)
        result = self.client.transform("uppercase", json.loads(JOB.read_text())["items"])
        self.assertEqual(result["execution_id"], original["execution_id"])
        self.assertEqual(result["newly_processed"], 0)
        self.assertEqual(self.client.serial(JOB)["results"], original["results"])

    def test_legacy_concurrent_resume(self):
        first = self.client.run(JOB, adaptive=True, workers="auto", schedule="balanced")
        second = orchestrate(JOB, self.db)
        self.assertEqual(first["results"], second["results"])
        self.assertEqual(second["telemetry"]["newly_completed"], 0)

    def test_flow_and_store(self):
        store = self.client.open_store(compact=True)
        first = self.client.flow(FLOW, parallel=2)
        again = self.client.flow(FLOW)
        self.assertEqual(first["outputs"], again["outputs"])
        self.assertEqual(len(store.events()), 6)

    def test_invalid_inputs_before_storage(self):
        for items in ("abc", [1], ["\ud800"], ["a"] * 100001):
            with self.assertRaises(sdk.InvalidWorkload):
                self.client.transform("uppercase", items)
        with self.assertRaises(sdk.InvalidWorkload):
            self.client.transform("unknown", [])
        self.assertFalse(self.db.exists())

    def test_bad_config(self):
        with self.assertRaises(ValueError):
            self.client.run(JOB, adaptive="false")
        with self.assertRaises(ValueError):
            self.client.open_store(compact="false")
        with self.assertRaises(ValueError):
            self.client.transform("uppercase", [], batch_size=True)
        self.assertFalse(self.db.exists())

    def test_persistent_only(self):
        for value in ("", ":memory:", None):
            with self.assertRaises(ValueError):
                sdk.Client(value)

    def test_unicode(self):
        result = self.client.transform("uppercase", ["straße", "é", ""])
        self.assertEqual(result["results"], ["STRASSE", "É", ""])

    def test_cli_resume(self):
        self.client.serial(JOB)
        p = self.command("serial", JOB, "--db", self.db)
        self.assertEqual(p.returncode, 0, p.stderr)
        data = json.loads(p.stdout)
        self.assertEqual(data["api_version"], 1)
        self.assertEqual(data["report"]["newly_processed"], 0)

    def test_cli_bad_usage(self):
        p = self.command("run", JOB, "--work", "private")
        self.assertEqual(p.returncode, 2)
        self.assertEqual(json.loads(p.stderr)["error"], "invalid_arguments")
        self.assertNotIn("private", p.stderr)

    def test_cli_workload_error(self):
        p = self.command("validate", FLOW)
        self.assertEqual(p.returncode, 1)
        self.assertEqual(json.loads(p.stderr)["error"], "invalid_workload")
        self.assertFalse(p.stdout)

    def test_cli_storage_error(self):
        p = self.command("serial", "private.slt")
        self.assertEqual(p.returncode, 1)
        self.assertEqual(json.loads(p.stderr)["error"], "storage_error")
        self.assertNotIn("private", p.stderr)
