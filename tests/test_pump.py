"""Regression checks for the single-writer simulated pump example."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import salt_services  # Resolve the checkout runtime.
from examples.pump.demo import Pump, run, render

ROOT = Path(__file__).resolve().parents[1]


class PumpTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.p = Pump(self.root)

    def test_boundaries_and_recovery(self):
        for i, temp in enumerate([79, 80, 80, 80, 79, 80, 79, 79], 1):
            frame = self.p.accept(i, temp, 20)
            self.assertEqual(frame["active"]["heat"], 3 <= i < 8)
            self.assertFalse(frame["active"]["flow"])
        self.assertEqual([e["event_id"] for e in self.p.app.events.pending()],
                         ["pump-01-3-heat-opened", "pump-01-8-heat-cleared"])

    def test_simultaneous_conditions(self):
        for i, flow in enumerate((19, 19, 20, 20), 1):
            self.p.accept(i, 80, flow)
        self.assertEqual([e["event_id"] for e in self.p.app.events.pending()],
                         ["pump-01-2-heat-opened", "pump-01-2-flow-opened", "pump-01-4-flow-cleared"])

    def test_missing_data_never_clears_open_fault(self):
        for i, t in enumerate([89, 89, 68, None, None, 67, 60], 1):
            row = self.p.accept(i, t, 42)
            self.assertEqual(row["active"]["heat"], 2 <= i < 7)
            self.assertEqual(row["active"]["signal"], 4 <= i < 7)
        self.assertEqual(len(self.p.app.events.pending()), 4)

    def test_invalid_inputs_do_not_change_state(self):
        self.p.accept(1, 52, 38)
        initial = self.p.app.state.get("pump")
        for raw in [(2, True, 0), (False, 52, 38), (2, -1, 42), (2, 50, 201),
                    (2, "55", 52), (2, 85, 0.1), (1, 53, 38), (3, 50, 38)]:
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                self.p.accept(*raw)
        self.assertEqual(self.p.app.state.get("pump"), initial)
        self.assertFalse(self.p.app.events.pending())

    def test_retry_after_event_storage_error(self):
        self.p.accept(1, 81, 30)
        with patch.object(self.p.app.events, "publish_many", side_effect=OSError()):
            with self.assertRaisesRegex(RuntimeError, "notify"):
                self.p.accept(2, 85, 30)
        self.assertFalse(self.p.app.events.pending())
        with self.assertRaises(ValueError):
            Pump(self.root).accept(2, 52, 30)
        Pump(self.root).accept(2, 85, 30)
        self.assertEqual(len(self.p.app.events.pending()), 1)

    def test_process_exit_after_publish_before_checkpoint(self):
        self.p.accept(1, 81, 30)
        code = """
import os, sys, salt_services
from examples.pump.demo import Pump
p = Pump(sys.argv[1])
original = p.app.events.publish_many
def stop(events):
    original(events)
    os._exit(75)
p.app.events.publish_many = stop
p.accept(2, 86, 32)
"""
        child = subprocess.run([sys.executable, "-B", "-c", code, str(self.root)],
                               cwd=ROOT, timeout=30)
        self.assertEqual(child.returncode, 75)
        self.assertIn("pending", self.p.app.state.get("pump")["value"])
        event, = self.p.app.events.pending()
        self.assertTrue(self.p.app.events.ack(event["event_id"]))
        pump = Pump(self.root)
        pump.accept(2, 86, 32)
        pump.accept(2, 86, 32)
        self.assertEqual(pump.app.state.get("pump")["value"]["last"]["seq"], 2)
        self.assertFalse(pump.app.events.pending())
        self.assertEqual(pump.app.monitor.snapshot()["databases"]["app"]["events"], 1)

    def test_saved_replay(self):
        data = run()
        self.assertEqual({k: v["messages"] for k, v in data["cases"].items()},
                         dict(heat=2, flow=2, signal=4, spike=0))
        self.assertTrue(all(c["health"] == "ok" and len(c["frames"]) == 12
                            for c in data["cases"].values()))
        page = render(data)
        self.assertNotIn("%%DATA%%", page)
        self.assertNotIn("script src", page)
