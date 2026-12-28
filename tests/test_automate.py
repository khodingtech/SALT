from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from salt_automate import Automate, METHODS
from salt_runtime.services.storage import Events
from salt_runtime.services.structure import template
from salt_runtime.studio.builder import DEFAULTS

ROOT = Path(__file__).resolve().parents[1]


class AutomateTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.now = 100
        self.engine = Automate(self.folder, clock=lambda: self.now)
        self.plan, self.inputs = template("machine")

    def create(self, seconds=60):
        self.engine.create("pump", self.plan, self.inputs, seconds=seconds)

    def status(self):
        return self.engine.view("pump")["jobs"][0]

    def test_idle_and_admission(self):
        a = self.engine
        self.assertEqual(a.tick(), 0)
        self.assertEqual(METHODS, set(DEFAULTS))
        for name in ("LPT1", "con", "jobs.json", "../job", "a"*49, "_tmp", 3):
            with self.assertRaises(ValueError):
                a.create(name, self.plan, self.inputs)
        for seconds in (True, 3, 86401, "60"):
            with self.assertRaises(ValueError):
                self.create(seconds)
        for value in ([], {"key": "a"*262144}, {"key": float("nan")}):
            with self.assertRaises(ValueError):
                a.create("a", self.plan, value)
        self.plan["steps"][0]["method"] = "cache.clear"
        with self.assertRaises(ValueError):
            self.create()
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_scheduled_sales_and_catchup(self):
        a = self.engine
        a.create("sales", *template("business"))
        with self.assertRaises(ValueError):
            a.create("SALES", *template("business"))
        self.assertEqual(a.tick(), 1)
        self.assertEqual(json.loads(a.view("sales")["preview"])["values"][0]["value"], "2100.50")
        self.now += 59
        self.assertEqual(a.tick(), 0)
        self.now += 3600
        b = Automate(self.folder, clock=lambda: self.now)
        self.assertEqual(b.tick(), 1)
        self.assertEqual(b.tick(), 0)
        self.assertEqual(b._app("sales").state.get("last_report")["version"], 2)
        self.assertEqual(len(b.view("sales")["history"]), 2)

    def test_file_trigger_and_pause(self):
        a = self.engine
        self.create(None)
        self.assertEqual(a.tick(), 1)
        a.control("pump", "pause")
        path = a.root/"pump.inputs.json"
        path.write_text(json.dumps(dict(self.inputs, event_id="next")))
        self.assertEqual(a.tick(), 0)
        a.control("pump", "resume")
        self.assertEqual(a.tick(), 1)
        self.assertEqual(a.tick(), 0)
        self.assertEqual(len(a._app("pump").events.pending()), 2)
        for raw in (b'{', b'{"x":1,"x":1}', b'{}'+b' '*262145, b'[]', b'{"x":NaN}'):
            path.write_bytes(raw)
            self.assertEqual(a.tick(), 0)
            self.assertEqual(self.status()["error"], "invalid_file")
        path.unlink()
        self.assertEqual(a.tick(), 0)
        path.write_text(json.dumps(dict(self.inputs, fault=False)))
        self.assertEqual(a.tick(), 1)
        self.assertIsNone(self.status()["error"])
        self.assertEqual(len(a.view("pump")["history"]), 3)

    def test_retry_pins_input_and_step_results(self):
        a = self.engine
        self.create(None)
        with patch.object(Events, "publish", side_effect=sqlite3.OperationalError):
            self.assertEqual(a.tick(), 1)
        self.assertEqual(self.status()["status"], "retrying")
        a._file("pump").write_text(json.dumps(dict(self.inputs, event_id="new")))
        self.now += 4
        self.assertEqual(a.tick(), 0)
        self.now += 1
        self.assertEqual(a.tick(), 1)
        app = a._app("pump")
        self.assertEqual(app.state.get("pump-01")["version"], 1)
        self.assertEqual(app.events.pending()[0]["event_id"], "reading-001")
        self.assertEqual(a.tick(), 1)
        self.assertEqual(len(app.events.pending()), 2)
        self.assertNotIn("temperature", json.dumps(a.view("pump")["history"]))

    def test_retry_budget_and_manual_recovery(self):
        a = self.engine
        self.create()
        with patch.object(Events, "publish", side_effect=OSError):
            for when in (100, 105, 120):
                self.now = when
                self.assertEqual(a.tick(), 1)
        self.now += 5000
        self.assertEqual(a.tick(), 0)
        self.assertEqual(self.status()["status"], "failed")
        a.control("pump", "retry")
        self.assertEqual(a.tick(), 1)
        self.assertEqual(a._app("pump").state.get("pump-01")["version"], 1)

    def test_permanent_error_and_fresh_run(self):
        a = self.engine
        self.create(None)
        a.tick()
        a._file("pump").write_text(json.dumps(dict(self.inputs, temperature=80)))
        a.tick()
        self.assertEqual(self.status()["error"], "conflict")
        self.assertEqual(a.view("pump")["history"][0]["step"], "alert")
        a._file("pump").write_text(json.dumps(dict(self.inputs, event_id="next")))
        self.assertEqual(a.tick(), 0)
        a.control("pump", "now")
        self.assertEqual(a.tick(), 1)
        self.assertEqual(self.status()["status"], "done")

    def test_concurrent_workers(self):
        self.create()
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda _: Automate(self.folder, clock=lambda: self.now).tick(), range(2)))
        self.assertEqual(sum(results), 1)
        self.assertEqual(len(self.engine.view("pump")["history"]), 1)

    def test_hard_exit_after_alert_commit(self):
        self.create(None)
        code = """
import sys, os
from salt_automate import Automate
from salt_runtime.services.storage import Events
publish = Events.publish
def crash(self, topic, event_id, payload):
    publish(self, topic, event_id, payload)
    os._exit(73)
Events.publish = crash
Automate(sys.argv[1]).tick()
"""
        result = subprocess.run([sys.executable, "-c", code, str(self.folder)], cwd=ROOT, timeout=30)
        self.assertEqual(result.returncode, 73)
        a = self.engine
        self.assertEqual(self.status()["status"], "running")
        self.assertEqual(a.tick(), 1)
        app = a._app("pump")
        self.assertEqual(app.state.get("pump-01")["version"], 1)
        self.assertEqual(len(app.events.pending()), 1)
        history = a.view("pump")["history"]
        self.assertEqual([r["status"] for r in history], ["done", "interrupted"])
        self.assertEqual(history[0]["run"], history[1]["run"])
