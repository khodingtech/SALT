"""Standalone and Studio CSV sales checks."""
from base64 import b64encode
from http.client import HTTPConnection
import json
from pathlib import Path
import tempfile
import threading
import unittest

import salt_studio
from salt_runtime.services.sales import analyze_csv, inspect_csv

FILE = (b"\xef\xbb\xbfOrder ID,Store,Amount,Name\r\n"
        b'001,"Cape, East",0.10,Ada\r\n'
        b'1,"Cape, East",0.20,Tumelo\r\n'
        b'1,"Cape, East",0.2,Other\r\n'
        b'002,Acornhoek,0.30,Rob\r\n')
COLS = dict(id="Order ID", branch="Store", sales="Amount")
SIMPLE = dict(id="id", branch="branch", sales="sales")


class SalesTests(unittest.TestCase):
    def test_preview_and_mapping(self):
        self.assertEqual(inspect_csv(FILE), dict(count=4, columns=[*COLS.values(), "Name"]))
        for mapping in (None, {}, dict(COLS, sales="Store"), dict(COLS, branch=[]),
                        dict(COLS, branch="missing"), dict(COLS, name="Name")):
            with self.assertRaises(ValueError):
                analyze_csv(FILE, mapping)

    def test_exact_cents_tie_and_private_fields(self):
        report = analyze_csv(FILE, COLS)
        self.assertEqual([report[k] for k in ("total","inserted","duplicates","sales")], [4,3,1,"0.60"])
        self.assertEqual(report["values"], [dict(group="Acornhoek", value="0.30", count=1),
                                             dict(group="Cape, East", value="0.30", count=2)])
        for text in ("Ada", "Tumelo", "001", "Name"):
            self.assertNotIn(text, json.dumps(report))

    def test_conflict_and_rejections_withhold_totals(self):
        data = FILE + b'002,Acornhoek,0.40,x\n003,A,-1,x\n004,A,,x\n,A,8,x\n'
        result = analyze_csv(data, COLS)
        self.assertEqual(result["rejected"], 4)
        self.assertEqual([e["record"] for e in result["issues"]], [5,6,7,8])
        self.assertEqual(result["issues"][0]["code"], "key_conflict")
        self.assertTrue(set(result).isdisjoint(["sales","values","branches"]))
        self.assertEqual(analyze_csv(FILE,COLS)["sales"], "0.60")

    def test_south_african_decimal_format(self):
        raw = b"id;branch;sales\n1;A;1234,5\n2;B;0,01"
        self.assertEqual(analyze_csv(raw, SIMPLE, style="decimal-comma")["sales"], "1234.51")
        with self.assertRaises(ValueError):
            inspect_csv(raw)
        with self.assertRaises(ValueError):
            analyze_csv(raw.replace(b",5",b".5"), SIMPLE, style="decimal-comma")
        report = analyze_csv(raw.replace(b",5",b",500"), SIMPLE, style="decimal-comma")
        self.assertEqual(report["rejected"], 1)

    def test_question_types(self):
        for question, expected in [("How many orders?",3), ("average sales","0.2000"),
                                   ("total sales in Acornhoek","0.30"), ("maximum sales","0.30"),
                                   ("how many orders in Cape, East?",2)]:
            result = analyze_csv(FILE, COLS, question)
            self.assertEqual(result["values"][0]["value"], expected)

    def test_restrict_questions(self):
        for question in ("", "how many rows by id", "show all", "total units", "minimum id",
                         "how many orders in", "sales by branch", "average sales in missing", "a"*513):
            with self.assertRaises(ValueError):
                analyze_csv(FILE, COLS, question)

    def test_limits(self):
        for raw in (b"", b"x"*262145, b"a,b,c\n", b"a,b,c\nx,y,\xff", b"a,b,b\nx,y,z",
                    b'a,b,c\nx,y,"z', b'a,b,c\nx,y,z,1', b'a,b,c\nx,y,\0',
                    b'a,b,c\n'+b'1,2,3\n'*5001):
            with self.assertRaises(ValueError):
                inspect_csv(raw)
        with self.assertRaises(ValueError):
            analyze_csv(b"id,branch,sales\n"+b"".join(f"{i},{i},1\n".encode() for i in range(201)), SIMPLE)

    def test_http(self):
        with tempfile.TemporaryDirectory() as tmp, salt_studio.serve(
                salt_studio.Studio(tmp, Path(tmp)/"jobs.db")) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            def send(body, token=server.token):
                conn = HTTPConnection(server.host, timeout=10)
                try:
                    conn.request("POST", "/sales", json.dumps(body),
                                 {"Authorization":"Bearer "+token, "Origin":"http://"+server.host,
                                  "Content-Type":"application/json"})
                    response = conn.getresponse()
                    return response.status, json.loads(response.read())
                finally:
                    conn.close()
            try:
                payload = dict(csv=b64encode(FILE).decode(), style="standard")
                self.assertEqual(send(payload,"wrong")[0],403)
                self.assertEqual(send(payload)[1],inspect_csv(FILE))
                for bad in (dict(payload,path="secret"),dict(payload,csv="!"),dict(payload,style=[]),
                            dict(payload,csv=b64encode(b"A"*262145).decode()),dict(payload,csv={"a":2})):
                    self.assertEqual(send(bad)[0],400)
                # The server rejects a large envelope before reading its body.
                conn = HTTPConnection(server.host, timeout=10)
                try:
                    conn.request("POST", "/sales", None, {"Authorization":"Bearer "+server.token,
                                 "Origin":"http://"+server.host, "Content-Type":"application/json",
                                 "Content-Length":"524289"})
                    self.assertEqual(conn.getresponse().status,400)
                finally:
                    conn.close()
                payload.update(columns=COLS, question="Total sales")
                self.assertEqual(send(payload)[1]["sales"], "0.60")
                self.assertEqual(list(Path(tmp).iterdir()),[])
            finally:
                server.shutdown()
