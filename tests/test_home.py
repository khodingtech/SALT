"""Studio Home exercises the same product APIs that developers use."""
from http.client import HTTPConnection
from io import BytesIO
import json
from pathlib import Path
import tempfile
import threading
import unittest
from zipfile import ZipFile

import salt_studio as studio
from salt_runtime import __version__, SALT
from salt_runtime.services.structure import execute
from salt_runtime.studio import home


class HomeTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.server = studio.serve(studio.Studio(self.root, self.root/"jobs.db"))
        self.addCleanup(self.server.server_close)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.shutdown)
        self.auth = {"Origin": "http://"+self.server.host, "Content-Type": "application/json",
                     "Authorization": "Bearer "+self.server.token}

    def request(self, payload=None, path="/home", auth=None):
        conn = HTTPConnection(self.server.host, timeout=10)
        try:
            if payload is None:
                conn.request("GET", path)
            else:
                conn.request("POST", path, json.dumps(payload), self.auth if auth is None else auth)
            response = conn.getresponse()
            return response.status, response.read()
        finally:
            conn.close()

    def test_all_routes(self):
        for path in ("/home", "/home.css", "/home.js", "/builder", "/"):
            status, body = self.request(path=path)
            self.assertEqual(status, 200)
            self.assertNotIn(self.server.token.encode(), body)
        status, data = self.request(dict(action="catalog"))
        self.assertEqual(status, 200)
        config = json.loads(data)
        self.assertEqual(config["version"], __version__)
        self.assertEqual(config["methods"], SALT.catalog())
        self.assertEqual(set(config["samples"]), set(home.TEMPLATES))

    def test_no_arbitrary_tasks_or_paths(self):
        for task in ("../../outside", "unknown", "catalog", [], None):
            for action in ("starter", "run"):
                self.assertEqual(self.request(dict(action=action, task=task))[0], 400)
        self.assertEqual(self.request(dict(action="starter", task="machine", file="x"))[0], 400)
        for key in self.auth:
            self.assertEqual(self.request(dict(action="starter", task="business"),
                                          auth={**self.auth, key:"wrong"})[0], 403)
        self.assertFalse(list(self.root.iterdir()))

    def test_demo_isolation(self):
        for _ in range(2):
            report = json.loads(self.request(dict(action="run", task="connect"))[1])
            self.assertEqual(report["delivery"], dict(created=1, delivered=1, acknowledged=1))
            self.assertEqual(report["compute"]["repeat_scan"], 0)
            self.assertNotIn("products", report)
            result = json.loads(self.request(dict(action="run", task="resume"))[1])
            self.assertEqual([result[k] for k in ("first", "resumed", "repeated")], [1, 2, 0])
        self.assertFalse(list(self.root.iterdir()))

    def test_generated_projects(self):
        (self.root/"private.txt").write_text("unrelated private data")
        for kind in home.TEMPLATES:
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as folder:
                status, body = self.request(dict(action="starter", task=kind))
                self.assertEqual(status, 200)
                with ZipFile(BytesIO(body)) as archive:
                    for name in archive.namelist():
                        self.assertTrue(name.startswith("salt-"+kind+"/"))
                        self.assertNotIn("..", name)
                        self.assertNotIn(b"unrelated private data", archive.read(name))
                    archive.extractall(folder)
                root = Path(folder)/("salt-"+kind)
                self.assertTrue((root/"Run-Project.cmd").is_file())
                result = execute(root/"salt.json", "app", root/"pipelines/main.json",
                                 root/"inputs/sample.json")
                self.assertTrue(result["ok"], result)

    def test_builder_agrees_with_home(self):
        config = json.loads(self.request(dict(action="config"), path="/pipeline")[1])
        for kind, inputs in home.catalog()["samples"].items():
            self.assertEqual(inputs, config["templates"][kind]["inputs"])
            request = dict(action="test", **config["templates"][kind])
            body = json.loads(self.request(request, path="/pipeline")[1])
            self.assertTrue(body["ok"], body)
        self.assertFalse(list(self.root.iterdir()))
