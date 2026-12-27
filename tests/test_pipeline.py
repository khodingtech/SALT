from contextlib import closing
from pathlib import Path
import json
import sqlite3
import tempfile
import unittest

import salt_services
from salt_runtime import Connect, SALT
from salt_runtime.services.bridge import handle
from salt_runtime.services.structure import create, template, execute, showcase
from salt_runtime.services.pipeline import MAX_BYTES


class PipelineTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.app = SALT(self.root/"app")
        self.plan, self.inputs = template("business")

    def test_dry_run_and_preflight(self):
        report = self.app.pipeline(self.plan, self.inputs, dry_run=True)
        self.assertEqual(report["steps"], ["load", "report", "answer", "vector", "save"])
        self.assertFalse(self.app.folder.exists())
        router = Connect().register("limited", self.app.folder,
                                    methods=[s["method"] for s in self.plan["steps"][:-1]])
        with self.assertRaises(ValueError):
            router.pipeline("limited", self.plan, self.inputs)
        self.assertFalse(self.app.folder.exists())

    def test_demo_results_and_replay(self):
        for _ in range(2):
            report = self.app.pipeline(self.plan, self.inputs)
            self.assertTrue(report["ok"])
            self.assertEqual(report["output"]["values"], [
                dict(group="Acornhoek", value="2100.50", count=2)])
        saved = self.app.state.get("last_report")["value"]
        self.assertEqual(saved["cache"], "hit")
        self.assertEqual(saved["vector"], self.app.rag.embed(saved["answer"]))
        self.assertEqual(report["output"]["rows"], 3)

    def test_guard_and_prior_commits(self):
        # Partial imports are still available by explicit choice.
        self.plan["steps"][0]["params"]["atomic"] = False
        self.inputs["records"][0]["units"] = -1
        result = self.app.pipeline(self.plan, self.inputs)
        self.assertEqual((result["failed_step"], result["error"]), ("report", "condition_failed"))
        self.assertIsNone(self.app.state.get("last_report"))
        self.assertEqual(len(self.app.data.rows("orders")), 2)
        answer = self.app.data.answer("orders", "total sales")
        self.assertEqual(answer["rejected_inputs"], 1)
        self.assertIn("Accepted rows only", answer["answer"])

    def test_missing_data_and_service_errors(self):
        result = self.app.pipeline(self.plan, {})
        self.assertEqual(result["error"], "invalid_input")
        result = self.app.pipeline(self.plan, dict(self.inputs, question="predict sales"))
        self.assertEqual((result["error"], result["failed_step"]), ("invalid_request", "answer"))
        self.assertNotIn("predict", json.dumps(result))

    def test_plan_validation(self):
        for change in ({"id": "load"}, {"method": "data.import_sqlite"},
                       {"id": "inputs"}, {"method": "__class__"},
                       {"bad": 1}, {"params": {"foo": {"$ref": "future"}}}):
            plan, inputs = template("business")
            plan["steps"][-1].update(change)
            with self.assertRaises((TypeError, ValueError)):
                self.app.pipeline(plan, inputs)
        for change in ({"steps":[]}, {"version":True}, {"output":"missing"},
                       {"steps":self.plan["steps"]*5}):
            with self.assertRaises(ValueError):
                self.app.pipeline(dict(self.plan, **change), self.inputs)
        self.assertFalse(self.app.folder.exists())

    def test_bounded_expansion(self):
        plan = dict(version=1, steps=[dict(id="save", method="state.put",
                    params=dict(key="x", value=[{"$ref":"inputs.large"}]*5))], output="save")
        report = self.app.pipeline(plan, {"large":"y"*(MAX_BYTES//4)})
        self.assertEqual(report["error"], "invalid_input")
        self.assertFalse(self.app.folder.exists())

    def test_machine(self):
        plan, inputs = template("machine")
        normal = self.app.pipeline(plan, dict(inputs, fault=False))
        self.assertEqual(normal["steps"][1]["status"], "skipped")
        self.assertEqual(normal["output"]["pending"], 0)
        for _ in range(2):
            self.assertEqual(self.app.pipeline(plan, inputs)["output"]["pending"], 1)
        conflict = self.app.pipeline(plan, dict(inputs, temperature=22))
        self.assertEqual(conflict["error"], "conflict")

    def test_pipeline_bridge_scoped(self):
        root = self.root / "sample"
        create(root, "business")
        config = root/"salt.json"

        def invoke():
            return handle(None, json.dumps(dict(pipeline=self.plan, inputs=self.inputs)).encode(),
                          project=config, product="app")
        self.plan["steps"][-1]["method"] = "cache.clear"
        self.assertEqual(invoke()["error"], "invalid_request")
        self.assertFalse((root/"var/app").exists())
        self.plan, _ = template("business")
        self.plan["output"] = "answer.values.0.group"
        self.assertEqual(invoke()["result"]["output"], "Acornhoek")

    def test_templates(self):
        for kind, report in showcase():
            self.assertTrue(report["ok"])
            root = self.root/kind
            create(root, kind)
            self.assertTrue((root/"tests/test_app.py").is_file())
            with self.assertRaises(FileExistsError):
                create(root, kind)
            r = execute(root/"salt.json", "app", root/"pipelines/main.json",
                        root/"inputs/sample.json", dry_run=True)
            self.assertTrue(r["dry_run"])
            self.assertFalse((root/"var/app").exists())

    def test_grammar(self):
        self.app.pipeline(self.plan, self.inputs)
        for question, expected in [("How many rows?", 3), ("What is the total sales?", "3900.50"),
                                   ("Average units", "3.3333"), ("maximum units", "5"),
                                   ("Minimum sales", "900.00")]:
            self.assertEqual(self.app.data.answer("orders", question)["values"][0]["value"], expected)
        for question in ("sum branch", "drop table orders", "average units yesterday",
                         "what about profit", "total missing", "sum units by unknown"):
            with self.assertRaises(ValueError):
                self.app.data.answer("orders", question)

    def test_ties_and_empty_table(self):
        app = self.app.data
        params = dict(key="id", schema={"id":"text", "sales":"money"})
        app.import_records("x", [{"id":"bad","sales":""}], **params)
        self.assertEqual(app.answer("x", "total sales")["values"], [])
        app.import_records("x", [{"id":"A","sales":"2.10"},{"id":"B","sales":"2.1"}], **params)
        self.assertEqual(len(app.answer("x", "Which id has the lowest total sales?")["values"]), 2)

    def test_records(self):
        source = self.inputs["records"]
        opts = dict(schema=self.plan["steps"][0]["params"]["schema"], key="id")
        source[0]["branch"] = 'ZA,"shop"'
        result = self.app.data.import_records("x", iter(source), **opts)
        self.assertEqual(result["inserted"], 3)
        self.assertEqual(self.app.data.rows("x")[0]["values"], source[0])
        with self.assertRaises(ValueError):
            self.app.data.import_records("y", [source[0], {}], **opts)
        self.assertEqual(self.app.data.rows("y"), [])

    def test_sql_read_only(self):
        source = self.root/"sales #1.db"
        with closing(sqlite3.connect(source)) as db:
            db.executescript("CREATE TABLE orders(id TEXT,n INTEGER);"
                             "INSERT INTO orders VALUES('01',15),('02',25);")
        args = dict(schema=dict(id="text", units="int"), key="id")
        before = source.read_bytes()
        self.app.data.import_sqlite("x", source, "SELECT id,n AS units FROM orders WHERE n>?",
                                    params=(20,), **args)
        self.assertEqual(self.app.data.rows("x")[0]["values"], dict(id="02", units=25))
        for sql in ("DELETE FROM orders", "ATTACH ':memory:' AS other", "PRAGMA user_version=5",
                    "SELECT id,id FROM orders", "SELECT id,randomblob(100) AS units FROM orders"):
            with self.assertRaises((sqlite3.Error, ValueError)):
                self.app.data.import_sqlite("y", source, sql, **args)
        self.assertEqual(source.read_bytes(), before)
        self.assertNotIn("data.import_sqlite", self.app.catalog())
        self.assertNotIn("data.import_frame", self.app.catalog())

    def test_consume_ack_after_success(self):
        plan, inputs = template("machine")
        router = Connect().register("app", self.app.folder)
        self.app.events.publish("sensors", "input-1", inputs)
        self.app.events.publish("sensors", "input-2", {"incomplete": True})
        result = router.consume("app", "sensors", plan, limit=2)
        self.assertEqual(result["acknowledged"], 1)
        self.assertEqual(result["failed_step"], "reading")
        self.assertEqual(self.app.events.pending(topic="sensors")[0]["event_id"], "input-2")
        self.assertEqual(len(self.app.events.pending(topic="maintenance")), 1)

    def test_consume_permissions_and_loops(self):
        plan, _ = template("machine")
        router = Connect().register("app", self.app.folder)
        router.register("other", self.root/"other", methods=["state.put"])
        for product, topic in (("other", "input"), ("app", "maintenance")):
            with self.assertRaises(ValueError):
                router.consume(product, topic, plan)
        plan["steps"][1] = dict(id="ack", method="events.ack", params=dict(event_id="a"))
        with self.assertRaises(ValueError):
            router.consume("app", "in", plan)
        self.assertFalse(self.app.folder.exists())
