from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import http.client
from http.server import BaseHTTPRequestHandler, HTTPServer
from io import BytesIO
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import salt_studio as studio
from salt_runtime import Connect
from salt_runtime.services.automate import Automate
from salt_runtime.services.connectors import InboxFull
from salt_runtime.services.storage import ConflictError, Events
from salt_runtime.services.structure import template
from salt_runtime.services.tabular import table

CSV = b"id,branch,sales,units\r\n001,Acornhoek,1200.50,3\r\n002,Polokwane,1800,5\r\n003,Acornhoek,900,2"
MACHINE = template("machine")[1]


def workbook(extra="", shared="Acornhoek"):
    buf = BytesIO()
    with ZipFile(buf, "w") as book:
        book.writestr("xl/workbook.xml", '<book xmlns:r="rel"><sheets><sheet r:id="s"/></sheets></book>')
        book.writestr("xl/_rels/workbook.xml.rels",
                      '<rels><rel Id="s" Target="worksheets/sheet1.xml"/></rels>')
        book.writestr("xl/sharedStrings.xml", '<sst><si><t>'+shared+'</t></si></sst>')
        book.writestr("xl/worksheets/sheet1.xml", """
        <worksheet><sheetData>
        <row><c r="A1" t="inlineStr"><is><t>branch</t></is></c>
        <c r="B1" t="inlineStr"><is><t>sales</t></is></c></row>
        <row><c r="A2" t="s"><v>0</v></c><c r="B2"><v>20.50</v></c></row>
        </sheetData>"""+extra+"</worksheet>")
    return buf.getvalue()


class ConnectorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.engine = Automate(self.root)
        self.engine.create("shop", *template("business"), inbox=True)
        self.c = self.engine.connectors

    def machine(self):
        self.engine.create("pump", *template("machine"), inbox=True)

    def test_sheet_limits_and_text(self):
        self.assertEqual(table(workbook(), ".xlsx"), [{"branch":"Acornhoek","sales":"20.50"}])
        for raw in (workbook("<f>1+1</f>"), workbook("<mergeCells/>"),
                    workbook(shared="x"*300000), b"invalid"):
            with self.assertRaises(ValueError):
                table(raw, ".xlsx")
        for raw in (b"name,name\nx,y", b"x,y\na", b"x,y\n", b"x\n"+b"1"*262144):
            with self.assertRaises(ValueError):
                table(raw, ".csv")

    def test_folder_and_restart(self):
        self.assertEqual(self.engine.tick(), 0)
        self.assertEqual(self.engine.view("shop")["history"], [])
        folder = self.c.folder("shop")
        (folder/"a.csv").write_bytes(b"not,a,table")
        (folder/"b.csv").write_bytes(CSV)
        self.assertEqual(self.engine.tick(), 1)
        first = self.engine.view("shop")
        self.assertIn("2100.50", first["preview"])
        self.assertIn("a.csv", first["inbox"]["warning"])
        self.assertEqual(Automate(self.root).tick(), 0)
        (folder/"a.csv").write_bytes(b"id,branch,sales,units\n004,Polokwane,900,3")
        self.assertEqual(self.engine.tick(), 1)
        self.assertIn("2700.00", self.engine.view("shop")["preview"])
        self.assertEqual((folder/"b.csv").read_bytes(), CSV)

    def test_submission_conflict_and_names(self):
        self.assertTrue(self.c.upload("shop","sales.csv", CSV)["created"])
        self.assertFalse(self.c.upload("shop","sales.csv", CSV)["created"])
        with self.assertRaises(ConflictError):
            self.c.upload("shop","sales.csv", CSV.replace(b"1800",b"9999"))
        for name in ("../escape.csv","a\\b.csv","other.xls","job:1.csv","x.exe"):
            with self.assertRaises(ValueError):
                self.c.upload("shop",name,CSV)
        with self.assertRaises(ValueError):
            self.c.submit("SHOP","a",MACHINE)
        with self.assertRaises(ValueError):
            self.c.upload("shop","f.json",b'{"x":1,"x":2}')
        with self.assertRaises(ValueError):
            self.engine.control("shop","now")

    def test_real_restart_of_active_delivery(self):
        self.machine()
        self.c.submit("pump","event1",MACHINE)
        code = """
import sys, os
from salt_automate import Automate
from salt_runtime.services.storage import Events
publish = Events.publish
def exit_after_commit(self, topic, event_id, payload):
    publish(self, topic, event_id, payload)
    os._exit(73)
Events.publish = exit_after_commit
Automate(sys.argv[1]).tick()
"""
        result = subprocess.run([sys.executable, "-c", code, str(self.root)],
                                cwd=Path(__file__).resolve().parents[1], timeout=30)
        self.assertEqual(result.returncode, 73)
        self.assertEqual(self.c.receipt("pump","api.event1")["status"], "running")
        self.assertEqual(self.engine.tick(), 1)
        self.assertEqual(self.c.receipt("pump","api.event1")["status"], "done")
        self.assertEqual(len(self.engine._app("pump").events.pending()), 1)
        self.assertEqual(self.engine._app("pump").state.get("pump-01")["version"], 1)

    def test_pause_fifo_and_skip(self):
        self.machine()
        self.engine.control("pump","pause")
        self.c.submit("pump","bad",{})
        self.c.submit("pump","good",MACHINE)
        self.assertEqual(self.engine.tick(), 0)
        self.engine.control("pump","resume")
        self.assertEqual(self.engine.tick(), 1)
        self.assertEqual(self.engine.tick(), 0)
        self.assertEqual(self.c.receipt("pump","api.bad")["status"], "failed")
        self.assertEqual(self.c.receipt("pump","api.good")["status"], "queued")
        self.engine.control("pump","skip")
        self.assertEqual(self.c.receipt("pump","api.bad")["status"], "skipped")
        self.assertEqual(self.engine.tick(), 1)
        self.assertEqual(self.c.receipt("pump","api.good")["status"], "done")

    def test_concurrency_and_backpressure(self):
        self.machine()
        with ThreadPoolExecutor(4) as pool:
            receipts = list(pool.map(lambda _: self.c.submit("pump","once",MACHINE), range(4)))
        self.assertEqual(sum(r["created"] for r in receipts), 1)
        with patch("salt_runtime.services.connectors.MAX_PENDING", 1):
            with self.assertRaises(InboxFull):
                self.c.submit("pump","another",MACHINE)
            self.assertFalse(self.c.submit("pump","once",MACHINE)["created"])
        self.assertEqual(self.engine.tick(), 1)
        self.assertEqual(self.engine.tick(), 0)

    def test_routed_event_ack_failure(self):
        self.machine()
        client = Connect().register("sensor",self.root/"external")
        client.call("sensor","events.publish",topic="readings",event_id="r1",payload=MACHINE)
        with patch.object(Events, "ack", side_effect=OSError):
            with self.assertRaises(OSError):
                self.c.route(client,"sensor","readings","pump")
        self.assertEqual(len(client.call("sensor","events.pending")), 1)
        self.assertEqual(self.c.route(client,"sensor","readings","pump"), dict(accepted=1,created=0))
        self.assertEqual(len(client.call("sensor","events.pending")), 0)
        self.assertEqual(self.engine.tick(), 1)
        self.assertEqual(self.engine.tick(), 0)
        denied = Connect().register("sensor",self.root/"external",methods=["events.pending"])
        with self.assertRaises(ValueError):
            self.c.route(denied,"sensor","readings","pump")

    def test_sql_readonly(self):
        path = self.root/"supplier.db"
        with closing(sqlite3.connect(path)) as db:
            db.execute("CREATE TABLE orders(id TEXT,branch TEXT,sales TEXT,units INTEGER)")
            db.execute("INSERT INTO orders VALUES('A','Acornhoek','1200.50',3)")
            db.commit()
        with self.assertRaises(sqlite3.DatabaseError):
            self.c.from_sqlite("shop","bad",path,"DELETE FROM orders")
        self.c.from_sqlite("shop","store1",path,"SELECT * FROM orders WHERE units>?",(1,))
        self.assertEqual(self.engine.tick(), 1)
        self.assertIn("1200.50",self.engine.view("shop")["preview"])

    def test_local_rest_source(self):
        class Source(BaseHTTPRequestHandler):
            def log_message(self,*args):
                pass

            def do_GET(self):
                self.send_response(200 if self.path == "/data?limit=1" else 302)
                self.send_header("Content-Type","application/json")
                self.end_headers()
                self.wfile.write(json.dumps(MACHINE).encode())
        self.machine()
        with HTTPServer(("127.0.0.1",0),Source) as server:
            threading.Thread(target=server.serve_forever,daemon=True).start()
            try:
                url = "http://127.0.0.1:"+str(server.server_port)
                self.c.from_api("pump","sample",url+"/data?limit=1")
                for bad in (url+"/redirect","file:///tmp/none","http://example.invalid","https://u:p@host"):
                    with self.assertRaises(ValueError):
                        self.c.from_api("pump","other",bad)
                self.assertEqual(self.engine.tick(),1)
            finally:
                server.shutdown()

    def test_webhook_scoping_status_and_replay(self):
        self.machine()
        with studio.serve(studio.Studio(self.root,self.root/"studio.db")) as server:
            threading.Thread(target=server.serve_forever,daemon=True).start()
            def call(path, auth, body=None, **extra):
                conn = http.client.HTTPConnection(server.host, timeout=5)
                headers = {"Content-Type":"application/json","Authorization":"Bearer "+auth,
                           "Idempotency-Key":"delivery-1", **extra}
                try:
                    conn.request("POST" if body is not None else "GET",path,
                                 json.dumps(body) if body is not None else None,headers)
                    response = conn.getresponse()
                    return response.status,json.loads(response.read())
                finally:
                    conn.close()
            try:
                origin = "http://"+server.host
                status, data = call("/automate",server.token,dict(action="credentials",name="pump"), Origin=origin)
                self.assertEqual(status,200)
                token = data["token"]
                endpoint = "/v1/inboxes/pump"
                self.assertEqual(call(endpoint,server.token,MACHINE)[0],403)
                self.assertEqual(call(endpoint,token,MACHINE,Origin=origin)[0],403)
                self.assertEqual(call(endpoint,token,MACHINE,Host="other")[0],403)
                self.assertEqual(call("/v1/inboxes/shop",token,MACHINE)[0],403)
                self.assertEqual(call("/automate",token,dict(action="view"),Origin=origin)[0],403)
                self.assertEqual(call(endpoint,token,MACHINE)[0],202)
                self.assertEqual(call(endpoint,token,MACHINE)[0],200)
                self.assertEqual(call(endpoint,token,dict(MACHINE,fault=False))[0],409)
                self.assertEqual(self.engine.tick(),1)
                self.assertEqual(self.engine.tick(),0)
                status, item = call(endpoint+"/delivery-1",token)
                self.assertEqual((status,item["status"]),(200,"done"))
                self.assertEqual(json.loads(item["preview"])["pending"],1)
                self.assertEqual(call(endpoint+"/missing",token)[0],404)
            finally:
                server.shutdown()
