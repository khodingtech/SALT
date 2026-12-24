"""Application services, restart boundaries and local bridge contract."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

import salt_services
from salt_runtime import ConflictError, SALT
from salt_runtime.services.bridge import handle, MAX_REQUEST

ROOT = Path(__file__).resolve().parents[1]


class ServicesTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "test app"
        self.salt = SALT(self.path)

    def test_catalog_and_assistant_without_disk(self):
        self.assertIn("state.get", self.salt.catalog())
        self.assertEqual(self.salt.ask("What is SALT?")["topic"], "purpose")
        self.assertEqual(self.salt.validate(ROOT / "examples/hello.slt")["total"], 3)
        self.assertFalse(self.path.exists())

    def test_json_round_trip_and_optimistic_updates(self):
        state = self.salt.state
        self.assertIsNone(state.get("prefs"))
        self.assertEqual(state.put("prefs", None, expected_version=0), {"version": 1})
        self.assertEqual(state.get("prefs"), {"value": None, "version": 1})
        data = {"currency": "R", "labels": ["é", True, 0.5]}
        state.put("prefs", data, expected_version=1)
        with self.assertRaises(ConflictError):
            state.put("prefs", {}, expected_version=1)
        self.assertEqual(SALT(self.path).state.get("prefs"), {"value": data, "version": 2})
        self.assertIsNone(SALT(self.path.parent / "other").state.get("prefs"))

    def test_replay_and_ack(self):
        queue = self.salt.events
        self.assertIsNone(queue.latest("meter"))
        self.assertTrue(queue.publish("meter", "a", {"value": 4})["created"])
        queue.publish("other", "b", {})
        queue.publish("meter", "c", {"value": 5})
        self.assertEqual(queue.pending(topic="meter", limit=1)[0]["event_id"], "a")
        self.assertEqual(queue.latest("meter")["event_id"], "c")
        self.assertTrue(queue.ack("a"))
        restarted = SALT(self.path).events
        self.assertFalse(restarted.publish("meter", "a", {"value": 4})["created"])
        self.assertFalse(restarted.ack("a"))
        self.assertEqual([e["event_id"] for e in restarted.pending()], ["b", "c"])
        with self.assertRaises(ConflictError):
            restarted.publish("meter", "a", {"value": 999})
        with self.assertRaises(ConflictError):
            restarted.publish("other", "a", {"value": 4})

    def test_cross_language_event_identity(self):
        events = self.salt.events
        events.publish("readings", "sensor.7", {"temp": 22.0, "ok": True})
        reply = handle(self.path, json.dumps({"method": "events.publish", "params": {
            "topic": "readings", "event_id": "sensor.7",
            "payload": {"ok": True, "temp": 22}}}).encode())
        self.assertFalse(reply["result"]["created"])
        with self.assertRaises(ConflictError):
            events.publish("readings", "sensor.7", {"temp": 22, "ok": 1})

    def test_concurrent_first_use(self):
        def worker(_):
            return SALT(self.path).events.publish("x", "same", [1, 2])["created"]
        with ThreadPoolExecutor(4) as pool:
            self.assertEqual(sum(pool.map(worker, range(12))), 1)
        self.assertEqual(len(self.salt.events.pending()), 1)

    def test_limits_before_write(self):
        for data in [float("inf"), float("nan"), 2**53, {2: "text"}, b"x",
                     "x"*65536, ["x"*1024]*200, object()]:
            with self.assertRaises(ValueError):
                self.salt.state.put("prefs", data)
        cycle = []
        cycle.append(cycle)
        with self.assertRaises(ValueError):
            self.salt.events.publish("topic", "key", cycle)
        for limit in [0, True, 51]:
            with self.assertRaises(ValueError):
                self.salt.events.pending(limit=limit)
        with self.assertRaises(ValueError):
            self.salt.state.put(" ", {})
        self.assertFalse(self.path.exists())

    def test_leaves_other_databases_alone(self):
        self.path.mkdir()
        with closing(sqlite3.connect(self.path / "app.db")) as db:
            db.execute("CREATE TABLE existing (n INTEGER)")
        with self.assertRaises(sqlite3.DatabaseError):
            self.salt.state.put("x", {})
        with closing(sqlite3.connect(self.path / "app.db")) as db:
            self.assertEqual(db.execute("SELECT name FROM sqlite_master").fetchall(),
                             [("existing",)])

    def test_runtime_and_app_schemas_stay_separate(self):
        self.salt.state.put("name", "shop")
        store = self.salt.jobs.open_store()
        self.salt.jobs.transform("uppercase", ["paint"])
        self.assertEqual(self.salt.jobs.transform("uppercase", ["paint"])["newly_processed"], 0)
        self.assertEqual(len(store.events()), 1)
        self.assertEqual(self.salt.events.pending(), [])
        self.assertEqual(self.salt.state.get("name")["value"], "shop")
        self.assertEqual(store.verify(), 1)
        self.assertEqual(len(self.salt.flow(ROOT / "examples/hello.flow.json")["outputs"]["digest"]), 3)

    def test_bridge_rejects_unlisted_or_invalid_input(self):
        for raw in [b"{}", b'{"method":"__class__"}', b'{"method":"jobs.open_store"}',
                    b'{"method":"catalog","method":"ask"}',
                    b'{"method":"state.put","params":{"key":"x","value":NaN}}',
                    b'{"method":"catalog","folder":"other"}', b" "*(MAX_REQUEST+1),
                    b'{"method":"events.ack","params":{}}', b'{"method":[]}', b"\xff"]:
            self.assertEqual(handle(self.path, raw)["error"], "invalid_request")
        self.assertFalse(self.path.exists())

    def test_process_exit_before_ack(self):
        # Kill the producer immediately after its durable receipt. No normal cleanup.
        code = ("import salt_services, os, sys; from salt_runtime import SALT; "
                "SALT(sys.argv[1]).events.publish('x', 'k', 7); os._exit(77)")
        proc = subprocess.run([sys.executable, "-c", code, str(self.path)], cwd=ROOT, timeout=20)
        self.assertEqual(proc.returncode, 77)

        def call(method, **params):
            raw = json.dumps({"method": method, "params": params}).encode()
            result = subprocess.run([sys.executable, str(ROOT / "salt_services.py"),
                                     "--folder", str(self.path)], input=raw,
                                    stdout=subprocess.PIPE, cwd=self.path.parent, timeout=20)
            reply = json.loads(result.stdout)
            self.assertEqual(result.returncode, int("error" in reply))
            return reply

        self.assertEqual(call("events.pending")["result"][0]["payload"], 7)
        self.assertFalse(call("events.publish", topic="x", event_id="k",
                              payload=7)["result"]["created"])
        self.assertEqual(call("events.publish", topic="x", event_id="k",
                              payload=8)["error"], "conflict")
        self.assertTrue(call("events.ack", event_id="k")["result"])
        self.assertEqual(call("events.pending")["result"], [])
