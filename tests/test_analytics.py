import csv
from decimal import localcontext
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from salt_data import project
from salt_runtime.errors import InvalidWorkload

ROOT = Path(__file__).resolve().parents[1]


def report(raw, operation="summary", **options):
    return project(raw, "csv", "x", operation, **options)


class ReportTests(unittest.TestCase):
    def test_decimal_sum_and_group_order(self):
        with localcontext() as ctx:
            ctx.prec = 2
            result = report(b"x,g\n0.1,B\n-50,A\n0.2,B\n-1,A", group_by="g")
        self.assertEqual(result["columns"], ["group", "count", "sum", "average", "min", "max"])
        self.assertEqual(result["records"], [["B", 2, "0.3", "0.15", "0.1", "0.2"],
                                             ["A", 2, "-51", "-25.5", "-50", "-1"]])

    def test_filter_before_numeric_conversion(self):
        result = report(b"x,g\n1,A\nno,B\n0,A\n0,A", where="g", equals="A")
        self.assertEqual(result["records"], [[3, "1", "0.333333333333333333", "0", "1"]])

    def test_count_text_and_blanks(self):
        self.assertEqual(report(b"x,g\n,B\nword,B\nhi,A", "count", group_by="g")["records"],
                         [["B", 2], ["A", 1]])

    def test_no_match(self):
        raw = b"x,g\n1,A"
        self.assertEqual(report(raw, where="g", equals="B")["records"], [[0, "0", None, None, None]])
        self.assertEqual(report(raw, group_by="g", where="g", equals="B")["records"], [])

    def test_numeric_rules(self):
        for value in (b"NaN", b"inf", b"1e999", b"1e-19", b" ", b"1_000", b"12.0.1"):
            with self.subTest(value=value), self.assertRaises(InvalidWorkload):
                report(b"x\n"+value)
        self.assertEqual(report(b"x\n1e-18\n1e29")["records"][0][1],
                         "100000000000000000000000000000.000000000000000001")

    def test_transformations(self):
        self.assertEqual(report(b"x\n2.345\n-2.355", "round")["records"], [["2.34"], ["-2.36"]])
        self.assertEqual(report(b"x\n-0\n-10", "absolute")["records"], [["0"], ["10"]])
        self.assertEqual(report(b"x\n A ", "trim")["records"], [["A"]])
        self.assertEqual(report("x\nÉ".encode(), "lowercase")["records"], [["é"]])

    def test_spreadsheet_text_and_numeric_results(self):
        raw = b'x,g\n-4,"  =1+1"'
        result = report(raw, group_by="g", output="csv")
        row = next(csv.DictReader(io.StringIO(result["source"])))
        self.assertEqual(row["group"], "'  =1+1")
        self.assertEqual(row["sum"], "-4")
        original = json.loads(report(raw, group_by="g", output="json")["source"])
        self.assertEqual(original[0]["group"], "  =1+1")

    def test_reject_invalid_combinations(self):
        for operation, group, output in (("trim", "x", "json"), ("summary", "z", "csv"),
                                         ("uppercase", None, "csv"), ("count", None, "slt")):
            with self.subTest(operation=operation), self.assertRaises(InvalidWorkload):
                report(b"x\n7", operation, group_by=group, output=output)

    def test_json_numbers(self):
        result = project(b'[{"x":1.25},{"x":-2.5}]', "json", "x", "summary", output="json")
        self.assertEqual(json.loads(result["source"])[0]["average"], "-0.625")

    def test_cli_report_and_overwrite_protection(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"out.json"
            command = [sys.executable, str(ROOT/"salt_data.py"), str(ROOT/"examples/shops.csv"),
                       "--column", "units", "--operation", "summary", "--group-by", "town",
                       "--out", str(path)]
            subprocess.run(command, capture_output=True, check=True)
            self.assertEqual(json.loads(path.read_bytes())[0]["sum"], "19")
            self.assertNotEqual(subprocess.run(command, capture_output=True).returncode, 0)
