import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import salt_data as data
from salt_runtime.core.serial import execute
from salt_runtime.errors import InvalidWorkload

ROOT = Path(__file__).resolve().parents[1]


class ImportTests(unittest.TestCase):
    def test_csv_quoting_order_and_bom(self):
        raw = b'\xef\xbb\xbfcode,name\r\n01,"a,b"\r\n02,skip\r\n01,"c\nd"\r\n01,"a,b"'
        result = data.project(raw, "csv", "name", where="code", equals="01")
        self.assertEqual((result["rows"], result["selected"]), (4, 3))
        self.assertEqual(json.loads(result["source"])["items"], ["a,b", "c\nd", "a,b"])

    def test_json_preserves_numeric_spelling(self):
        raw = b'[{"x":1.20,"a":"x"},{"a":"y","x":12345678901234567890123456789}]'
        result = data.project(raw, "json", "x", "sha256")
        self.assertEqual(json.loads(result["source"]), dict(version=1, operation="sha256",
                         items=["1.20", "12345678901234567890123456789"]))

    def test_invalid_json(self):
        for raw in (b'[]', b'[{"x":1,"x":2}]', b'[{"x":null}]', b'[{"x":true}]',
                    b'[{"x":[]}]', b'[{"x":NaN}]', b'[{"x":1},{"y":1}]', b'[{"x":"\\ud800"}]'):
            with self.subTest(raw=raw), self.assertRaises(InvalidWorkload):
                data.project(raw, "json")

    def test_invalid_csv(self):
        for raw in (b'', b'a,a\n1,2', b'a,\n1,2', b'a\n1,2', b'a\n"broken', b'a\n\xff'):
            with self.subTest(raw=raw), self.assertRaises(InvalidWorkload):
                data.project(raw, "csv")

    def test_limits_before_filter(self):
        for raw in (b'a\n'+b'x\n'*100001, b'x'*(data.FILE_BYTES+1), b','*1000001):
            with self.assertRaises(InvalidWorkload):
                data.project(raw, "csv", where="a", equals="absent")

    def test_unknown_columns_and_operation(self):
        for options in (dict(column="z"), dict(where="a"), dict(equals=""),
                        dict(where="z", equals=""), dict(operation="custom")):
            with self.assertRaises(InvalidWorkload):
                data.project(b'a\nx', "csv", **options)

    def test_empty_match(self):
        result = data.project(b'a\nx', "csv", where="a", equals="")
        self.assertEqual(json.loads(result["source"])["items"], [])

    def test_cli_no_overwrite_and_resume(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder)/"out.slt"
            db = Path(folder)/"test.db"
            command = [sys.executable, str(ROOT/"salt_data.py"), str(ROOT/"examples/shops.csv"),
                       "--column", "shop", "--where", "town", "--equals", "Acornhoek",
                       "--operation", "uppercase", "--out", str(target)]
            subprocess.run(command, check=True, capture_output=True)
            self.assertEqual(execute(target, db)["results"], ["MARKET", "BAKERY, EAST"])
            self.assertEqual(execute(target, db)["newly_processed"], 0)
            original = target.read_bytes()
            self.assertNotEqual(subprocess.run(command, capture_output=True).returncode, 0)
            self.assertEqual(target.read_bytes(), original)
