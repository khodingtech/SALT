"""Compute, caching and product integration invariants."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import salt_services
from salt_runtime import Connect, SALT
from salt_runtime.services import cache, compute
from salt_runtime.services.bridge import handle
from salt_runtime.services.kit import demo

SCHEMA = dict(id="text", kind="text", price="money", qty="int")
HEADER = "id,kind,price,qty\n"
ROWS = "a,food,2.50,3\nb,tools,1.10,-3\nc,food,2.51,4"


class ComputeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)/"shop"
        self.salt = SALT(self.folder)
        self.cache = self.salt.cache

    def load(self, rows=ROWS, dataset="stock", **kwargs):
        return self.salt.data.import_csv(dataset, HEADER + rows, key="id", schema=SCHEMA, **kwargs)

    def summary(self, columns=None, group_by=None):
        return self.salt.compute.summarize("stock", columns or ["qty", "price"],
                                           group_by=group_by, use_cache=True)

    def test_exact_totals_in_one_pass(self):
        self.load()
        report = self.salt.compute.summarize("stock", ["price", "qty"], group_by="kind")
        self.assertEqual(report["cache"], "off")
        self.assertEqual(report["rows_scanned"], 3)
        prices, qty = report["results"]
        self.assertEqual(prices["groups"][0], dict(group="food", count=2, minimum="2.50",
                         maximum="2.51", total="5.01", mean="2.5050"))
        self.assertEqual(qty["groups"][1]["total"], "-3")
        self.assertEqual(qty, self.salt.data.analyze("stock", "qty", group_by="kind"))
        self.assertEqual(self.cache.stats()["reports"], 0)

    def test_no_scan_on_restart_and_distinct_query_keys(self):
        self.load()
        report = self.summary()
        self.assertEqual(report["cache"], "stored")
        with patch.object(compute, "_scan", side_effect=AssertionError):
            again = SALT(self.folder).compute.summarize("stock", ["qty", "price"], use_cache=True)
        self.assertEqual(again["results"], report["results"])
        self.assertEqual((again["cache"], again["rows_scanned"]), ("hit", 0))
        self.assertEqual(self.summary(["price", "qty"])["cache"], "stored")
        self.assertEqual(self.summary(group_by="kind")["cache"], "stored")
        self.assertEqual(self.summary(["price"])["cache"], "stored")

    def test_partial_resume_and_unrelated_import(self):
        self.load(batch_size=1, max_batches=1)
        self.assertEqual(self.summary()["rows"], 1)
        self.load(dataset="unrelated")
        self.assertEqual(self.summary()["cache"], "hit")
        self.load()
        after = self.summary()
        self.assertEqual(after["rows_scanned"], 3)
        self.assertEqual(after["results"][0]["groups"][0]["total"], "4")
        self.load("a,food,2.50,3\nd,food,bad,3")
        self.assertEqual(self.summary()["cache"], "hit")
        self.load("e,food,9.95,10")
        self.assertEqual(self.summary()["results"][0]["groups"][0]["total"], "14")

    def test_cache_failure_still_returns_result(self):
        self.load()
        with patch.object(cache, "_write", side_effect=sqlite3.OperationalError("busy")):
            result = self.summary()
        self.assertEqual(result["cache"], "skipped")
        self.assertEqual(self.summary()["results"], result["results"])

    def test_stale_snapshot_not_published(self):
        self.load()
        with patch.object(compute, "_revision", side_effect=[3, 4]):
            self.assertEqual(self.summary()["cache"], "skipped")
        self.assertEqual(self.cache.stats()["reports"], 0)

    def test_large_report_skips_cache(self):
        self.load()
        with patch.object(cache, "REPORT_LIMIT", 20):
            self.assertEqual(self.summary()["cache"], "skipped")
        self.assertEqual(self.cache.stats()["reports"], 0)

    def test_validation(self):
        self.load()
        for fields in (["kind"], [], "qty", ["qty", "qty"], [1], ["x"]*9):
            with self.assertRaises(ValueError):
                self.salt.compute.summarize("stock", fields)
        for params in (dict(use_cache=1), dict(group_by="unknown")):
            with self.assertRaises(ValueError):
                self.salt.compute.summarize("stock", ["qty"], **params)
        self.assertEqual(self.cache.stats()["reports"], 0)

    def test_embed_batch(self):
        texts = ["Stock check", "Mopani", "Stock check"]
        with patch.object(compute.Knowledge, "embed", wraps=self.salt.rag.embed) as fn:
            batch = self.salt.compute.embed_many(texts)
            self.assertEqual(fn.call_count, 2)
        self.assertEqual([batch["vectors"][i] for i in batch["positions"]],
                         [self.salt.rag.embed(t) for t in texts])
        for bad in ([], "stock", [None], ["the"], ["a"*8193], ["one"]*129, ["b"*8192]*9):
            with self.assertRaises(ValueError):
                self.salt.compute.embed_many(bad)
        self.assertFalse(self.folder.exists())

    def test_expiry_and_json_null(self):
        self.load()
        with patch("salt_runtime.services.cache.time") as clock:
            clock.time.return_value = 1000
            self.cache.put("item", None, ttl=10)
            self.summary()
            self.assertEqual(self.cache.get("item"), {"hit": True, "value": None})
            clock.time.return_value = 1010
            self.assertEqual(self.cache.get("item"), {"hit": False})
            self.assertEqual(self.summary()["cache"], "hit")
            clock.time.return_value = 1600
            self.assertEqual(self.cache.stats()["reports"], 0)
            self.assertEqual(self.summary()["cache"], "stored")

    def test_bounds_and_overwrite(self):
        for ttl in (True, -1, 0, 86401, 2.5):
            with self.assertRaises(ValueError):
                self.cache.put("k", 1, ttl=ttl)
        for value in (float("inf"), "x"*65536, {1: "bad"}):
            with self.assertRaises(ValueError):
                self.cache.put("k", value)
        self.assertFalse(self.folder.exists())
        with patch.object(cache, "ENTRY_LIMIT", 2):
            for key in "abac":
                self.cache.put(key, key)
            self.assertFalse(self.cache.get("b")["hit"])
            self.assertEqual(self.cache.stats()["entries"], 2)
        with patch.object(cache, "BYTE_LIMIT", 9):
            self.cache.put("last", "1234567")
            self.assertEqual(self.cache.stats()["entries"], 1)
            self.assertEqual(self.cache.stats()["payload_bytes"], 9)
        self.assertTrue(self.cache.delete("last"))
        self.assertFalse(self.cache.delete("last"))

    def test_cache_separation_and_monitor(self):
        self.load()
        self.summary()
        self.cache.put("key-private", "secret-value")
        self.assertFalse(SALT(self.folder.parent/"other").cache.get("key-private")["hit"])
        snap = self.salt.monitor.snapshot(verify=True)
        self.assertEqual(snap["databases"]["data"]["cached_reports"], 1)
        self.assertNotIn("secret-value", json.dumps(snap))
        self.assertNotIn("key-private", json.dumps(snap))
        self.assertEqual(self.cache.clear(), 1)
        self.assertEqual(self.summary()["cache"], "hit")
        self.assertEqual(self.cache.clear(area="report"), 1)
        self.assertEqual(self.summary()["cache"], "stored")
        self.assertEqual(len(self.salt.data.rows("stock")), 3)

    def test_application_cannot_forge_reports(self):
        self.load()
        real = self.summary()
        with closing(sqlite3.connect(self.folder/"data.db")) as db:
            key = db.execute("SELECT key FROM salt_cache").fetchone()[0]
        self.assertFalse(self.cache.get(key)["hit"])
        self.cache.put(key, {"results": []})
        self.assertEqual(self.summary()["results"], real["results"])

    def test_restricted_router_and_bridge(self):
        self.load()
        router = Connect().register("view", self.folder, methods=["compute.summarize"])
        with self.assertRaises(ValueError):
            router.call("view", "cache.clear")
        self.assertEqual(router.call("view", "compute.summarize",
                                     dataset="stock", columns=["qty"])["rows"], 3)
        resp = handle(self.folder, b'{"batch":[{"method":"cache.put","params":{"key":"x","value":5}},'
                      b'{"method":"cache.get","params":{"key":"x"}}]}')
        self.assertEqual(resp["result"][1]["result"], {"hit": True, "value": 5})

    def test_concurrent_readers(self):
        self.load()
        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(lambda _: self.summary(), range(10)))
        self.assertTrue(all(r["results"] == results[0]["results"] for r in results))
        self.assertEqual(self.cache.stats()["reports"], 1)

    def test_demo(self):
        result = demo()
        self.assertEqual(result["compute"]["first_scan"], 3)
        self.assertEqual(result["compute"]["repeat_scan"], 0)
        self.assertEqual(result["compute"]["cache"], "hit")
