"""Verify CSV imports under bad input, restarts, concurrency and process failure."""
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
from salt_runtime.services.bridge import handle
from salt_runtime.services.data import MAX_FILE, MAX_RECORDS
from salt_runtime.services.data_cli import FIELDS, STOCK

ROOT = Path(__file__).resolve().parents[1]


class DataTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name) / "local demo"
        self.app = SALT(self.folder)
        self.data = self.app.data

    def load(self, text=STOCK, **options):
        return self.data.import_csv("stock", text, schema=FIELDS, key="sku", **options)

    def test_resume_and_replay(self):
        first = self.load(batch_size=2, max_batches=1)
        self.assertFalse(first["complete"])
        self.assertEqual((first["processed"], first["inserted"]), (2, 2))
        self.assertEqual(len(self.data.rows("stock")), 2)
        second = SALT(self.folder).data.import_csv("stock", "\ufeff" + STOCK, key="sku",
                                                   schema=dict(reversed(list(FIELDS.items()))))
        self.assertTrue(second["complete"])
        self.assertEqual(first["import_id"], second["import_id"])
        self.assertEqual((second["inserted"], second["duplicates"], second["rejected"],
                          second["newly_processed"]), (4, 1, 2, 5))
        repeat = self.load()
        self.assertEqual((repeat["newly_processed"], repeat["batches"]), (0, 0))
        self.assertEqual(self.data.status(first["import_id"])["processed"], 7)
        self.assertIsNone(self.data.status("unknown"))

    def test_cross_platform_newlines_share_checkpoints(self):
        sample = STOCK.replace("Paint", '"White\nPaint"')
        first = self.load(sample.replace("\n", "\r\n"), batch_size=2, max_batches=1)
        second = self.load(sample)
        self.assertEqual(first["import_id"], second["import_id"])
        self.assertEqual(second["newly_processed"], 5)
        self.assertEqual(self.load(sample.replace("\n", "\r"))["newly_processed"], 0)
        self.assertEqual(self.data.rows("stock")[0]["values"]["item"], "White\nPaint")

    def test_paging_and_conflicts(self):
        report = self.load()
        first = self.data.rows("stock", limit=2)
        second = self.data.rows("stock", after=first[-1]["sequence"])
        self.assertEqual([r["values"]["sku"] for r in first + second], ["001", "002", "004", "005"])
        self.assertEqual(first[0]["values"]["quantity"], 10)
        self.assertEqual(second[0]["values"]["item"], "Tape, blue")
        self.assertEqual(first[1]["values"]["price"], "1.50")
        imp = report["import_id"]
        self.assertEqual(self.data.issues(imp, limit=1),
                         [{"record": 3, "field": "quantity", "code": "invalid_uint"}])
        self.assertEqual(self.data.issues(imp, after=3),
                         [{"record": 6, "field": "sku", "code": "key_conflict"}])

    def test_corrected_file_keeps_original(self):
        report = self.load()
        update = self.load(STOCK.replace("Brush,-2", "Brush,2"))
        self.assertNotEqual(update["import_id"], report["import_id"])
        self.assertEqual((update["inserted"], update["rejected"]), (1, 1))
        self.assertEqual(self.data.status(report["import_id"])["rejected"], 2)
        self.assertEqual(len(self.data.rows("stock")), 5)
        with self.assertRaises(ConflictError):
            self.data.import_csv("stock", STOCK, key="sku", schema=dict(FIELDS, price="text"))
        self.assertEqual(self.data.import_csv("other", STOCK, key="sku", schema=FIELDS)["inserted"], 4)

    def test_types_and_multiline_records(self):
        report = self.data.import_csv(
            "readings", 'price,delta,id\r\n00.5,-12,"café\nB"\r\n.123,2,A\n1,3,\n1,2\n'
            '1,9007199254740992,C\n3.456,0,D\n',
            schema={"id": "text", "delta": "int", "price": "money"}, key="id")
        self.assertEqual(self.data.rows("readings")[0]["values"],
                         {"id": "café\nB", "price": "0.50", "delta": -12})
        self.assertEqual([r["code"] for r in self.data.issues(report["import_id"])],
                         ["invalid_money", "required", "wrong_column_count", "invalid_int", "invalid_money"])

    def test_preflight_no_partial_writes(self):
        for bad in ("", "sku,item,quantity,price\n", "sku,sku,price,quantity\na,a,0,1",
                    STOCK + '"unterminated', STOCK + "\x00", STOCK + "x"*MAX_FILE,
                    STOCK + "\n"*MAX_RECORDS, "foo,bar\nx,y"):
            with self.assertRaises(ValueError):
                self.load(bad, batch_size=1)
        for args in ({"batch_size": True}, {"batch_size": 1001}, {"max_batches": 0}):
            with self.assertRaises(ValueError):
                self.load(**args)
        self.assertFalse(self.folder.exists())

    def test_reject_unrelated_database(self):
        self.folder.mkdir()
        with closing(sqlite3.connect(self.folder / "data.db")) as conn:
            conn.execute("CREATE TABLE existing (id INTEGER)")
        with self.assertRaises(sqlite3.DatabaseError):
            self.load()
        with closing(sqlite3.connect(self.folder / "data.db")) as conn:
            self.assertEqual(conn.execute("SELECT name FROM sqlite_master").fetchall(), [("existing",)])

    def test_independent_services(self):
        self.app.state.put("title", "SALT")
        self.app.events.publish("topic", "1", {})
        self.app.jobs.transform("uppercase", ["test"])
        self.load()
        self.assertEqual(self.app.state.get("title")["value"], "SALT")
        self.assertEqual(len(self.app.events.pending()), 1)
        self.assertEqual(self.app.jobs.transform("uppercase", ["test"])["newly_processed"], 0)
        self.assertEqual({p.name for p in self.folder.glob("*.db")}, {"app.db", "jobs.db", "data.db"})

    def test_concurrent_resume(self):
        with ThreadPoolExecutor(4) as pool:
            runs = list(pool.map(lambda _: self.load(batch_size=1), range(4)))
        self.assertEqual(sum(r["newly_processed"] for r in runs), 7)
        self.assertTrue(all(r["complete"] for r in runs))
        self.assertEqual(len(self.data.rows("stock")), 4)
        self.assertEqual(len(self.data.issues(runs[0]["import_id"])), 2)

    def test_hard_exit_in_uncommitted_batch(self):
        script = """
import os, sys, salt_services
from salt_runtime import SALT
from salt_runtime.services import data
from salt_runtime.services.data_cli import FIELDS, STOCK
original = data._insert
def interrupt(db, dataset, key, schema, header, row):
    result = original(db, dataset, key, schema, header, row)
    if row[0] == '004':
        os._exit(77)
    return result
data._insert = interrupt
SALT(sys.argv[1]).data.import_csv("stock", STOCK, key="sku", schema=FIELDS, batch_size=3)
"""
        proc = subprocess.run([sys.executable, "-c", script, str(self.folder)], cwd=ROOT, timeout=15)
        self.assertEqual(proc.returncode, 77)
        self.assertEqual(len(self.data.rows("stock")), 2)
        resumed = self.load()
        self.assertEqual((resumed["newly_processed"], resumed["inserted"],
                          resumed["duplicates"], resumed["rejected"]), (4, 4, 1, 2))
        self.assertEqual(len(self.data.issues(resumed["import_id"])), 2)
        self.assertEqual(self.load()["newly_processed"], 0)

    def test_bridge_and_command(self):
        answer = json.loads(subprocess.check_output([
            sys.executable, str(ROOT / "salt_data.py"), "import", str(ROOT / "examples/stock.csv"),
            "--schema", str(ROOT / "examples/stock.schema.json"), "--key", "sku", "--dataset",
            "stock", "--folder", str(self.folder)], cwd=self.folder.parent, timeout=15))
        def call(method, **params):
            return handle(self.folder, json.dumps(dict(method=method, params=params)).encode())
        self.assertEqual(call("data.status", import_id=answer["import_id"])["result"]["inserted"], 4)
        self.assertEqual(len(call("data.rows", dataset="stock")["result"]), 4)
        self.assertEqual(call("data.rows", dataset="stock", limit=51)["error"], "invalid_request")
        self.assertEqual(call("data.import_csv", file="stock.csv")["error"], "invalid_request")
        self.assertEqual(call("data.import_csv", dataset="stock", key="sku", schema=FIELDS,
                              text=STOCK)["result"]["duplicates"], 1)
