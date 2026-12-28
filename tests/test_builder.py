import http.client
import json
from pathlib import Path
import tempfile
import threading
import unittest

import salt_studio as studio
from salt_runtime.services.structure import template
from salt_runtime import SALT


class BuilderTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.model = studio.Studio(self.folder, self.folder/"test.db")
        self.builder = studio.Builder(self.model.files)
        self.plan, self.inputs = template("business")

    def request(self, action, **changes):
        request = dict(action=action, plan=self.plan, inputs=self.inputs)
        return self.builder.request({**request, **changes})

    def test_check_and_run(self):
        config = self.request("config")
        self.assertEqual(config["templates"]["business"]["plan"], self.plan)
        self.assertTrue(self.request("check")["dry_run"])
        result = self.request("test")
        self.assertEqual(result["output"]["values"][0]["value"], "2100.50")
        self.assertEqual(json.loads(result["steps"][0]["preview"])["inserted"], 3)
        self.assertGreaterEqual(result["steps"][0]["elapsed_ms"], 0)
        self.assertGreaterEqual(result["elapsed_ms"], 0)
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_isolation(self):
        plan, inputs = template("machine")
        result = self.request("test", plan=plan, inputs=inputs)
        self.assertEqual(result["output"]["pending"], 1)
        inputs["fault"] = False
        result = self.request("test", plan=plan, inputs=inputs)
        self.assertEqual(result["output"]["pending"], 0)
        self.assertEqual(result["steps"][1]["status"], "skipped")

    def test_failed_guard(self):
        self.inputs["records"][0]["sales"] = "wrong"
        report = self.request("test")
        self.assertFalse(report["ok"])
        self.assertEqual(report["failed_step"], "load")
        self.assertEqual(report["error"], "batch_rejected")
        self.assertEqual(report["issue"], dict(record=1, field="sales", reason="invalid_money"))
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_save_load(self):
        self.assertEqual(self.request("save", name="first")["files"], ["first"])
        path = self.folder/"first.pipeline.json"
        self.assertEqual(json.loads(path.read_text()), self.plan)
        self.assertNotIn("Acornhoek", path.read_text())
        with self.assertRaises(FileExistsError):
            self.request("save", name="first", plan=template("machine")[0])
        self.assertEqual(self.request("load", name="first")["plan"], self.plan)
        self.assertEqual(self.model.library(), [])

    def test_paths(self):
        for name in ("NUL", "cOn", "../other", "test.slt", "/abs", "x"*65, "", None):
            with self.assertRaises(ValueError):
                self.request("save", name=name)
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_scope(self):
        for method in ("data.import_sqlite", "cache.clear", "jobs.transform", "__class__"):
            self.plan["steps"][-1]["method"] = method
            with self.assertRaises(ValueError):
                self.request("test")
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_previews_and_regular_clients(self):
        data = "w" * 6000
        plan = dict(version=1, steps=[dict(id="set",method="state.put",params=dict(key="k",value=data)),
                                     dict(id="read",method="state.get",params=dict(key="k"))], output="read")
        report = self.request("test", plan=plan)
        self.assertTrue(report["steps"][1]["truncated"])
        self.assertEqual(len(report["steps"][1]["preview"]), 4096)
        self.assertEqual(report["output"]["value"], data)
        regular = SALT(self.folder).pipeline(plan)
        self.assertEqual(set(regular["steps"][1]), {"id", "method", "status"})

    def test_browser_boundaries(self):
        with studio.serve(self.model) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            def post(body, **changes):
                headers = {"Authorization":"Bearer "+server.token,"Content-Type":"application/json",
                           "Origin":"http://"+server.host}
                conn = http.client.HTTPConnection(server.host,timeout=10)
                try:
                    conn.request("POST","/pipeline",body,{**headers,**changes})
                    r = conn.getresponse()
                    return r.status, json.loads(r.read())
                finally:
                    conn.close()
            try:
                for key in ("Authorization","Content-Type","Origin","Host"):
                    self.assertEqual(post("{}",**{key:"invalid"})[0],403)
                self.assertEqual(post('{"action":"test","action":"save"}')[0],400)
                ok, response = post(json.dumps(dict(action="test", plan=self.plan,inputs=self.inputs)))
                self.assertEqual(ok,200)
                self.assertTrue(response["ok"])
            finally:
                server.shutdown()
