import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Barrier
import unittest
from unittest.mock import patch

import salt_flow as flow
from salt_runtime.store import Store


ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples/hello.flow.json"


class FlowTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / "flow.db"
        self.path = self.db.with_suffix(".json")
        self.doc = json.loads(EXAMPLE.read_text())

    def execute(self, **kwargs):
        self.path.write_text(json.dumps(self.doc))
        return flow.run(self.path, self.db, **kwargs)

    def test_parallel_join(self):
        barrier = Barrier(2)
        original = flow._execute_job

        def synchronized(job, *args, **kwargs):
            if job["step"] != "digest":
                barrier.wait(timeout=10)
            return original(job, *args, **kwargs)

        with patch.object(flow, "_execute_job", synchronized):
            report = self.execute(parallel=2)
        expected = [hashlib.sha256(s.encode()).hexdigest()
                    for s in ("ACORNHOEK", "KHODING TECHNOLOGIES", "SALT")]
        self.assertEqual(report["outputs"], {"digest": expected})
        self.assertEqual(report["waves"], [["team", "town"], ["digest"]])

    def test_checkpoint_and_events(self):
        store = Store(self.db, compact=True)
        first = self.execute(parallel=2)
        self.doc["steps"] = dict(reversed(list(self.doc["steps"].items())))
        again = self.execute()
        self.assertEqual(first["flow_id"], again["flow_id"])
        self.assertEqual(first["outputs"], again["outputs"])
        self.assertTrue(all(not r["newly_processed"] for r in again["steps"].values()))
        self.assertEqual(len(store.events()), 6)

    def test_changed_definition(self):
        before = self.execute()
        self.doc["steps"]["digest"]["needs"].reverse()
        after = self.execute()
        self.assertNotEqual(before["flow_id"], after["flow_id"])
        self.assertNotEqual(before["outputs"], after["outputs"])

    def test_hard_exit(self):
        code = """
import salt_flow as flow
import sys
execute = flow._execute_job
def crash(job, *args, **kwargs):
    if job['step'] == 'digest':
        kwargs['crash_after'] = 2
    return execute(job, *args, **kwargs)
flow._execute_job = crash
flow.run(sys.argv[1], sys.argv[2])
"""
        process = subprocess.run([sys.executable, "-c", code, str(EXAMPLE), str(self.db)],
                                 cwd=ROOT, timeout=30)
        self.assertEqual(process.returncode, 77)
        report = self.execute()
        self.assertEqual([r["newly_processed"] for r in report["steps"].values()], [0, 0, 1])
        self.assertEqual(len(report["outputs"]["digest"]), 3)

    def test_invalid_graph_before_writes(self):
        for deps in ([], ["missing"], ["digest"], ["town", "town"], ["town", {}]):
            self.doc["steps"]["digest"]["needs"] = deps
            with self.assertRaises(flow.InvalidWorkload):
                self.execute()
            self.assertFalse(self.db.exists())

    def test_cycle(self):
        self.doc["steps"]["town"] = dict(operation="uppercase", needs=["digest"])
        with self.assertRaises(flow.InvalidWorkload):
            self.execute()

    def test_no_custom_operations(self):
        self.doc["steps"]["digest"]["operation"] = "shell"
        with self.assertRaises(flow.InvalidWorkload):
            self.execute()
        self.assertFalse(self.db.exists())

    def test_empty_pipeline(self):
        self.doc["steps"]["team"]["items"] = []
        self.doc["steps"]["town"]["items"] = []
        self.assertEqual(self.execute()["outputs"], {"digest": []})

    def test_limits(self):
        for value in (0, True, 9):
            with self.assertRaises(ValueError):
                self.execute(parallel=value)
        self.doc["steps"]["team"]["items"] = ["a"] * 50000
        with self.assertRaises(flow.InvalidWorkload):
            self.execute()
        self.assertFalse(self.db.exists())

    def test_output_budget(self):
        with patch.object(flow, "OUTPUT_BYTES", 40):
            with self.assertRaises(flow.InvalidWorkload):
                self.execute()

    def test_duplicate_definition(self):
        self.path.write_text('{"version":1,"steps":{},"steps":{}}')
        with self.assertRaises(flow.InvalidWorkload):
            flow.run(self.path, self.db)

    def test_failure_blocks_children(self):
        with patch.object(flow, "_execute_job", side_effect=OSError) as runner:
            with self.assertRaises(OSError):
                self.execute()
        self.assertNotIn("digest", [call.args[0]["step"] for call in runner.call_args_list])
