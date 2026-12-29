"""Verify the same sales contract through trusted and restricted interfaces."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import salt_services
from salt_runtime import SALT, Connect
from salt_runtime.services.sales import analyze_csv
from salt_runtime.studio.builder import Builder


class AppSalesTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "no saved state"
        self.app = SALT(self.folder)
        self.text = "id,branch,sales\n001,A,0.10\n1,A,0.20\n1,A,0.2\n2,B,0.30"
        self.columns = dict(id="id", branch="branch", sales="sales")

    def bridge(self, body):
        return salt_services.handle(self.folder, json.dumps(body).encode())

    def test_default_python_and_bridge(self):
        reference = analyze_csv(self.text.encode(), self.columns)
        self.assertEqual(reference["sales"], "0.60")
        self.assertEqual(len(reference["values"]), 2)
        self.assertEqual(self.app.sales.analyze(self.text), reference)
        report = self.bridge(dict(method="sales.analyze", params=dict(text=self.text)))
        self.assertEqual(report, dict(version=1, result=reference))
        self.assertFalse(self.folder.exists())

    def test_custom_headers_and_locale(self):
        params = dict(text="Order;Shop;ZAR\n1;Café;5,25", style="decimal-comma")
        result = self.app.sales.inspect(**params)
        self.assertEqual(result, dict(count=1, columns=["Order", "Shop", "ZAR"]))
        with self.assertRaises(ValueError):
            self.app.sales.analyze(**params)
        params.update(columns=dict(id="Order", branch="Shop", sales="ZAR"),
                      question="Total sales in Café")
        self.assertEqual(self.app.sales.analyze(**params)["values"][0]["value"], "5.25")

    def test_project_permissions(self):
        router = Connect().register("reader", self.folder, methods=["sales.inspect"])
        self.assertEqual(router.call("reader", "sales.inspect", text=self.text)["count"], 4)
        for method in ("sales.analyze", "state.put", "sales.__dict__"):
            with self.assertRaises(ValueError):
                router.call("reader", method, text=self.text)
        self.assertEqual(set(router.call("reader", "catalog")), {"catalog", "sales.inspect"})

    def test_check_conflict_in_batch(self):
        req = dict(method="sales.analyze", params=dict(text=self.text+"\n2,B,0.31"))
        report, info = self.bridge(dict(batch=[req,dict(method="sales.inspect",params=req["params"])]))["result"]
        self.assertNotIn("sales", report["result"])
        self.assertEqual(report["result"]["issues"][0]["code"], "key_conflict")
        self.assertEqual(info["result"]["count"], 5)

    def test_fail_closed(self):
        for params in [dict(path="orders.csv"), dict(text="orders.csv"), dict(text=["001"]),
                       dict(text=self.text, path="orders.csv"), dict(text=self.text, columns={}),
                       dict(text=self.text, question="unknown"), dict(text="x"*262145)]:
            self.assertEqual(self.bridge(dict(method="sales.analyze", params=params)),
                             dict(version=1, error="invalid_request"))

    def test_builder_and_pipeline(self):
        plan = dict(version=1, steps=[dict(id="check", method="sales.analyze",
                                            params=dict(text={"$ref":"inputs.csv"}))],
                    output="check")
        inputs = dict(csv=self.text)
        expected = self.app.sales.analyze(self.text)
        self.assertEqual(self.app.pipeline(plan, inputs)["output"], expected)
        self.assertEqual(Builder(None).request(dict(action="test", plan=plan, inputs=inputs))["output"], expected)
        self.assertFalse(self.folder.exists())

    def test_scheduled_checks_guard_downstream_writes(self):
        from salt_runtime.services.automate import Automate
        engine = Automate(self.folder.parent)
        plan = dict(version=1, steps=[
            dict(id="check", method="sales.analyze", params=dict(text={"$ref":"inputs.csv"})),
            dict(id="save", method="state.put", require=dict(ref="check.rejected", equals=0),
                 params=dict(key="last", value={"$ref":"check.sales"}))
        ], output="check.sales")
        engine.create("good", plan, dict(csv=self.text))
        engine.create("bad", plan, dict(csv=self.text+"\n2,B,0.31"))
        engine.tick()
        self.assertEqual(engine._app("good").state.get("last")["value"], "0.60")
        self.assertIsNone(engine._app("bad").state.get("last"))
