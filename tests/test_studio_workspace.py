import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import salt_studio
from salt_runtime import InvalidWorkload
from salt_runtime.store import Store
from salt_runtime.studio.workspace import EDITOR_BYTES

JOB = json.dumps(dict(version=1, operation="uppercase", items=["private-item", "b"]))


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = self.root / "live.db"
        self.model = salt_studio.Studio(self.root, self.db)
        self.files = self.model.files
        self.files.save("local.slt", JOB)

    def launch(self, name="local.slt", benchmark=False):
        self.model.start(name, workers=1, benchmark=benchmark)
        self.model.thread.join(30)
        self.assertFalse(self.model.thread.is_alive())
        return self.model.view()

    def test_save_and_edit(self):
        self.assertEqual(self.model.edit("local.slt"), JOB)
        with self.assertRaises(FileExistsError):
            self.files.save("local.slt", JOB.replace("b", "c"))
        self.assertEqual(self.model.edit("local.slt"), JOB)

    def test_invalid_definition_not_published(self):
        for name, text in [("bad.slt", "{}"), ("bad.flow.json", JOB)]:
            with self.assertRaises(InvalidWorkload):
                self.files.save(name, text)
            self.assertFalse((self.root/name).exists())

    def test_scoped_editor(self):
        for name in ("../escape.slt", "CON.slt", "file.py", "a/b.slt", "x:stream.slt"):
            with self.assertRaises(ValueError):
                self.files.save(name, JOB)
        with self.assertRaises(ValueError):
            self.files.save("big.slt", "a"*(EDITOR_BYTES+1))
        with self.assertRaises(ValueError):
            self.model.edit(str(self.root/"local.slt"))

    def test_history_across_restart(self):
        self.launch()
        rows = salt_studio.Studio(self.root, self.db).files.recent()
        self.assertEqual(rows[0]["count"], 2)
        self.assertNotIn("private-item", self.files.history.read_text())
        self.assertNotIn("PRIVATE-ITEM", self.files.history.read_text())

    def test_history_limit(self):
        for i in range(102):
            self.files.remember(dict(name=str(i)), 0)
        entries = self.files.recent()
        self.assertEqual((len(entries), entries[0]["name"], entries[-1]["name"]), (100,"101","2"))

    def test_history_failure_keeps_results(self):
        self.files.history.write_text("bad")
        view = self.launch()
        self.assertTrue(view["history_error"])
        self.assertEqual(view["count"], 2)
        self.assertEqual(self.files.history.read_text(), "bad")

    def test_verified_legacy_backup(self):
        self.launch()
        before = self.db.read_bytes()
        name = self.model.snapshot()
        self.assertEqual(self.files.backups(), [name])
        restored = self.root / self.model.snapshot(name)
        self.assertNotEqual(restored, self.db)
        self.assertEqual(self.db.read_bytes(), before)
        other = salt_studio.Studio(self.root, restored)
        other.start("local.slt")
        other.thread.join(10)
        self.assertEqual(other.view()["new"], 0)

    def test_explicit_store_snapshot(self):
        store = Store(self.db, compact=True)
        self.launch()
        name = self.model.snapshot()
        store.acknowledge_many(e["event_id"] for e in store.events())
        copy = Store(self.root / self.model.snapshot(name))
        self.assertEqual(len(copy.events(pending=True)), 2)
        self.assertEqual(store.events(pending=True), [])

    def test_invalid_snapshot(self):
        with self.assertRaises(ValueError):
            self.model.snapshot("../outside.db")
        self.db.write_text("invalid")
        with self.assertRaises(sqlite3.DatabaseError):
            self.model.snapshot()
        self.assertEqual(self.files.backups(), [])

    def test_benchmark_isolation(self):
        view = self.launch(benchmark=True)
        self.assertEqual(view["status"], "completed")
        self.assertEqual(len(view["samples"]), 3)
        self.assertEqual(sorted(view["samples"])[1], view["median_ms"])
        self.assertEqual(self.files.recent()[0]["median_ms"], view["median_ms"])
        self.assertFalse(self.db.exists())

    def test_mismatch_rejected(self):
        with patch.object(self.model, "_trial", side_effect=[({"x":["A"]},{}),({"x":["B"]},{})]):
            view = self.launch(benchmark=True)
        self.assertEqual(view["error"], "result_mismatch")
        self.assertNotIn("median_ms", view)

    def test_flow_benchmark(self):
        self.files.save("job.flow.json", json.dumps(dict(version=1,steps={
            "x":dict(operation="uppercase",items=["ß"])})))
        view = self.launch("job.flow.json", benchmark=True)
        self.assertEqual(view["rows"], [["x", 0, "SS"]])
        self.assertEqual(len(view["samples"]), 3)
        self.assertFalse(self.db.exists())
