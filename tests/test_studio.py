import http.client
import json
from pathlib import Path
import tempfile
import threading
import unittest

import salt_studio as studio
from salt_runtime import ExecutionError
from salt_runtime.core.concurrent import orchestrate
from salt_runtime.flow import run


ROOT = Path(__file__).resolve().parents[1]


class StudioTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.db = self.root / "test.db"
        self.job = self.root / "local.slt"
        self.job.write_text(json.dumps(dict(version=1, operation="uppercase",
                                            items=[str(i) for i in range(45)])))
        self.model = studio.Studio(self.root, self.db)
        self.addCleanup(self.finish)

    def finish(self):
        if self.model.thread:
            self.model.thread.join(30)
            self.assertFalse(self.model.thread.is_alive())

    def launch(self, name="local.slt"):
        self.model.start(name)
        self.finish()
        return self.model.view()

    def test_no_idle_writes(self):
        view = self.model.view()
        self.assertEqual(view["library"], ["local.slt"])
        self.assertFalse(self.db.exists())

    def test_job_resume_and_paging(self):
        view = self.launch()
        self.assertEqual(view["status"], "completed")
        self.assertEqual((view["new"], view["done"], view["count"]), (45, 45, 45))
        self.assertEqual(len(view["rows"]), 20)
        self.assertEqual(self.model.view(40)["rows"][-1], ["Results", 44, "44"])
        self.assertEqual(self.launch()["new"], 0)

    def test_flow_resume(self):
        flow = self.root / "work.flow.json"
        flow.write_bytes((ROOT / "examples/hello.flow.json").read_bytes())
        first = self.launch(flow.name)
        second = self.launch(flow.name)
        self.assertEqual(first["count"], 3)
        self.assertEqual(first["rows"], second["rows"])
        self.assertTrue(all(r["newly_processed"] == 0 for r in second["steps"].values()))

    def test_invalid_definition(self):
        self.job.write_text('{"items":["private"]}')
        view = self.launch()
        self.assertEqual(view["error"], "invalid_workload")
        self.assertNotIn("private", json.dumps(view))
        self.assertFalse(self.db.exists())

    def test_input_scope(self):
        for bad in ("../local.slt", str(self.job), "test.db", "no.slt"):
            with self.assertRaises(ValueError):
                self.model.start(bad)
        for workers in (0, True, 9):
            with self.assertRaises(ValueError):
                self.model.start(self.job.name, workers)
        self.assertFalse(self.db.exists())

    def test_single_run_and_stop(self):
        from unittest.mock import patch
        def paused(*args, **kw):
            kw["_cancel"].wait(5)
            raise ExecutionError("cancelled", "stop")
        with patch("salt_runtime.studio.model.orchestrate", paused):
            self.model.start(self.job.name)
            with self.assertRaises(ValueError):
                self.model.start(self.job.name)
            self.model.cancel()
            self.finish()
        self.assertEqual(self.model.view()["status"], "stopped")
        self.assertEqual(self.launch()["count"], 45)

    def test_stop_real_supervisor(self):
        event = threading.Event()
        event.set()
        with self.assertRaises(ExecutionError) as caught:
            orchestrate(self.job, self.db, workers=1, _cancel=event)
        self.assertEqual(caught.exception.code, "cancelled")
        self.assertEqual(self.launch()["done"], 45)

    def test_stop_flow(self):
        event = threading.Event()
        event.set()
        with self.assertRaises(ExecutionError):
            run(ROOT / "examples/hello.flow.json", self.db, _cancel=event)
        self.assertFalse(self.db.exists())

    def test_http_boundary(self):
        server = studio.serve(self.model)
        self.addCleanup(server.server_close)
        self.assertEqual(server.server_address[0], "127.0.0.1")
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.shutdown)
        def request(path, headers, payload="{}"):
            conn = http.client.HTTPConnection(server.host, timeout=5)
            try:
                conn.request("POST", path, payload, headers)
                response = conn.getresponse()
                return response.status, response.read()
            finally:
                conn.close()
        auth = {"Authorization": "Bearer "+server.token, "Origin": "http://"+server.host,
                "Content-Type": "application/json"}
        for key in ("Host", "Origin", "Authorization", "Content-Type"):
            self.assertEqual(request("/run", {**auth, key: "bad"})[0], 403)
        self.assertEqual(request("/run", auth, "x"*5000)[0], 400)
        self.assertEqual(request("/view", auth)[0], 200)
        self.assertEqual(request("/unknown", auth)[0], 404)
        self.assertFalse(self.db.exists())
