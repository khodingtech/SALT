"""Local platform contracts. No internet, hosted models or special hardware required."""
import json
from math import isclose
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import salt_services
from salt_runtime import Connect, ConflictError, SALT
from salt_runtime.services.bridge import handle
from salt_runtime.services.kit import init, html_report, demo


class PlatformTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.app = SALT(self.root / "shop")
        self.rag = self.app.rag
        self.network = Connect().register("shop", self.app.folder).register("desk", self.root/"desk")

    def stock(self):
        return self.app.data.import_csv(
            "stock", "id,group,price,units\na,one,2.10,1\nb,one,10.05,2\nc,two,2.10,3",
            schema={"id": "text", "group": "text", "price": "money", "units": "int"}, key="id")

    def test_monitor_read_only_and_payload_free(self):
        unused = self.app.monitor.snapshot()
        self.assertTrue(all(d["status"] == "unused" for d in unused["databases"].values()))
        self.assertFalse(self.app.folder.exists())
        self.app.state.put("secret-key", "private value")
        self.app.events.publish("private-topic", "a", "private event")
        self.stock()
        self.rag.index("private document", "Top secret information.")
        self.app.jobs.transform("uppercase", ["private input"])
        before = {p: p.stat().st_mtime_ns for p in self.app.folder.iterdir()}
        report = self.app.monitor.snapshot(verify=True, pending_limit=1)
        self.assertEqual(before, {p: p.stat().st_mtime_ns for p in self.app.folder.iterdir()})
        self.assertNotIn("private", json.dumps(report))
        self.assertNotIn("secret", json.dumps(report))
        self.assertIn("event_backlog", report["alerts"])
        self.assertEqual(report["databases"]["data"]["records"], 3)
        self.assertEqual(report["databases"]["jobs"]["serial_results"], 1)
        self.assertEqual(report["databases"]["knowledge"]["documents"], 1)
        self.assertEqual(report["status"], "attention")

    def test_monitor_broken_database(self):
        self.app.folder.mkdir()
        p = self.app.folder / "data.db"
        p.write_bytes(b"unreadable database")
        self.assertIn("data_unavailable", self.app.monitor.snapshot()["alerts"])
        self.assertEqual(p.read_bytes(), b"unreadable database")

    def test_monitor_incomplete_and_invalid(self):
        self.app.data.import_csv("s", "id,x\n1,-1\n2,1", key="id",
                                 schema={"id": "text", "x": "uint"}, batch_size=1, max_batches=1)
        self.assertTrue({"incomplete_imports", "import_issues"} <= set(self.app.monitor.snapshot()["alerts"]))

    def test_atomic_publish(self):
        items = [dict(topic="test", event_id="id", payload=v) for v in [1, 2]]
        with self.assertRaises(ConflictError):
            self.app.events.publish_many(items)
        self.assertEqual(self.app.events.pending(), [])
        result = self.app.events.publish_many([items[0]] * 2)
        self.assertEqual([r["created"] for r in result], [True, False])
        for invalid in ([], items * 501, [dict(topic="x")]):
            with self.assertRaises(ValueError):
                self.app.events.publish_many(invalid)

    def test_retry_after_destination_commit(self):
        self.app.events.publish("alarm", "same-id", {"reading": 7})
        with patch("salt_runtime.services.storage.Events._ack_many", side_effect=OSError):
            with self.assertRaises(OSError):
                self.network.relay("shop", "desk", "alarm")
        self.assertEqual(len(self.app.events.pending()), 1)
        result = self.network.relay("shop", "desk", "alarm")
        self.assertEqual(result, {"created": 0, "delivered": 1, "acknowledged": 1})
        self.assertEqual(len(self.network.call("desk", "events.pending")), 1)
        self.assertEqual(self.network.relay("shop", "desk", "alarm")["delivered"], 0)
        for args in [("desk", "shop", "relay/shop/alarm"), ("shop", "shop", "alarm")]:
            with self.assertRaises(ValueError):
                self.network.relay(*args)

    def test_scoped_calls(self):
        self.network.register("read", self.root / "read", methods=["monitor.snapshot"])
        self.assertEqual(set(self.network.call("read", "catalog")), {"catalog", "monitor.snapshot"})
        for method in ["state.put", "rag.generate", "jobs.open_store", "__dict__", "monitor.__class__"]:
            with self.assertRaises(ValueError):
                self.network.call("read", method)
        with self.assertRaises(ValueError):
            self.network.relay("shop", "read", "stock")
        with self.assertRaises(ValueError):
            self.network.register("duplicate", self.app.folder)
        self.assertFalse(self.app.folder.exists())

    def test_bridge_batch(self):
        calls = [{"method":"state.put", "params":{"key":"v", "value":7}},
                 {"method":"bad"}, {"method":"state.get", "params":{"key":"v"}}]
        responses = handle(self.app.folder, json.dumps({"batch": calls}).encode())["result"]
        self.assertEqual(responses[1], {"error": "invalid_request"})
        self.assertEqual(responses[2]["result"]["value"], 7)
        self.assertEqual(handle(self.app.folder, b'{"batch":[]}')["error"], "invalid_request")
        with self.assertRaises(ValueError):
            self.network.batch("shop", calls*7)

    def test_config_and_scaffolding(self):
        project = self.root / "project"
        init(project)
        router = Connect.load(project/"salt.json")
        self.assertEqual(set(router.monitor()), {"desk", "shop"})
        self.assertIn("SALT Monitor", html_report(router.monitor()))
        self.assertTrue((project / "tests/test_stock.py").is_file())
        with self.assertRaises(FileExistsError):
            init(project)
        config = project / "salt.json"
        for item in [{"folder":"../escape", "methods":[]}, {"folder":"shop", "methods":None},
                     {"folder":"shop", "methods":["__class__"]}]:
            config.write_text(json.dumps({"version":1, "products":{"test":item}}))
            with self.assertRaises(ValueError):
                Connect.load(config)

    def test_aggregate_and_top(self):
        self.stock()
        stats = self.app.data.analyze("stock", "price", group_by="group")["groups"]
        self.assertEqual(stats[0], dict(group="one", count=2, minimum="2.10",
                                        maximum="10.05", mean="6.0750", total="12.15"))
        self.assertEqual(self.app.data.analyze("stock", "units")["groups"][0]["total"], "6")
        self.assertEqual([r["values"]["id"] for r in self.app.data.top("stock", "price")],
                         ["b", "a", "c"])
        self.assertEqual(self.app.data.top("stock", "units", limit=1,
                                          descending=False)[0]["values"]["units"], 1)
        with self.assertRaises(ValueError):
            self.app.data.analyze("stock", "id")
        with self.assertRaises(ValueError):
            self.app.data.top("stock", "invalid")

    def test_exact_large_numbers(self):
        self.app.data.import_csv("t", "key,n\na,9007199254740991\nb,9007199254740991",
                                 key="key", schema={"key":"text", "n":"int"})
        stats = self.app.data.analyze("t", "n")["groups"][0]
        self.assertEqual(stats["total"], "18014398509481982")

    def test_vectors_and_unicode(self):
        text = "Café prices in Acornhoek"
        emb = self.rag.embed(text)
        self.assertTrue(isclose(sum(v*v for v in emb["values"]), 1))
        self.assertEqual(emb, self.rag.embed("CAFE\u0301 PRICES IN ACORNHOEK"))
        self.assertFalse(self.app.folder.exists())
        self.rag.index("notes", text)
        row = self.rag.vectors()[0]
        for key in emb:
            self.assertEqual(row[key], emb[key])
        self.assertEqual(self.rag.vectors(after=row["sequence"]), [])

    def test_scoped_search_replace_delete(self):
        self.rag.index("policy", "Returns accepted for 30 days.", collection="a")
        self.rag.index("policy", "Returns accepted for 10 days.", collection="b")
        self.assertFalse(self.rag.index("policy", "Returns accepted for 30 days.", collection="a")["changed"])
        answer = SALT(self.app.folder).rag.answer("Returns?", collection="a")
        self.assertIn("30 days", answer["answer"])
        self.assertEqual(answer["citations"], [dict(source="policy", part=1)])
        self.assertEqual(self.rag.search("Returns"), [])
        self.rag.index("policy", "No cash handling.", collection="a")
        self.assertEqual(self.rag.search("Returns", collection="a"), [])
        self.assertTrue(self.rag.delete("policy", collection="a"))
        self.assertFalse(self.rag.delete("policy", collection="a"))
        self.assertIn("10 days", self.rag.answer("Returns", collection="b")["answer"])

    def test_generate_and_no_match(self):
        self.rag.index("help", "Desk opening time is 09:00.\n\nBring your pass.")
        seen = []
        def generator(question, context):
            seen.append(context)
            return "The handbook says " + context[0]["text"]
        self.assertIsNone(self.rag.generate("rainforecast", generator)["answer"])
        self.assertEqual(seen, [])
        result = self.rag.generate("desk opening time", generator)
        self.assertIn("09:00", result["answer"])
        self.assertFalse(result["verified"])
        self.assertEqual(seen[0][0]["source"], "help")
        self.assertEqual(len(self.rag.vectors()), 2)
        self.assertNotIn("rag.generate", self.app.catalog())

    def test_invalid_index_is_non_destructive(self):
        self.rag.index("guide", "Receipt for returns")
        for bad in ("", "x"*65537, "the of and", "ok\x00", "a"*8200):
            with self.assertRaises(ValueError):
                self.rag.index("guide", bad)
        self.assertTrue(self.rag.search("receipt"))
        with self.assertRaises(ValueError):
            self.rag.search("long " * 65)
        with self.assertRaises(ValueError):
            self.rag.search("returns", limit=11)

    def test_offline_demo(self):
        with patch("socket.socket", side_effect=AssertionError):
            report = demo()
        self.assertEqual(report["low_stock"]["item"], "Brush")
        self.assertEqual(report["delivery"]["created"], 1)
        self.assertEqual(report["guidance"]["citations"][0]["source"], "shop-handbook")
