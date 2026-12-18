import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import salt_validation as validation
from salt_errors import InvalidWorkload


class Limits(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "limits.slt"

    def write(self, items, op="uppercase"):
        self.path.write_text(json.dumps(dict(version=1, operation=op, items=items)),
                             encoding="utf-8")

    def test_file_boundary(self):
        self.write(["abc"])
        with patch.object(validation, "FILE_BYTES", self.path.stat().st_size):
            self.assertEqual(validation.load_job(self.path)["items"], ["abc"])
            with self.path.open("ab") as stream:
                stream.write(b" ")
            with self.assertRaisesRegex(InvalidWorkload, "file"):
                validation.load_job(self.path)

    def test_large_sparse_file(self):
        with self.path.open("wb") as stream:
            stream.truncate(256 * 1024**2)
        with self.assertRaisesRegex(InvalidWorkload, "file"):
            validation.load_job(self.path)

    def test_aggregate_bytes(self):
        self.write(["é", "é"])
        with patch.object(validation, "INPUT_BYTES", 3):
            with self.assertRaisesRegex(InvalidWorkload, "input"):
                validation.load_job(self.path)

    def test_output_expansion(self):
        self.write(["ﬃ"])
        with patch.object(validation, "OUTPUT_BYTES", 2):
            with self.assertRaisesRegex(InvalidWorkload, "output"):
                validation.load_job(self.path)

    def test_hash_output(self):
        self.write(["", ""], "sha256")
        with patch.object(validation, "OUTPUT_BYTES", 127):
            with self.assertRaisesRegex(InvalidWorkload, "output"):
                validation.load_job(self.path)

    def test_item_count(self):
        self.write([""] * 100000)
        self.assertEqual(len(validation.load_job(self.path)["items"]), 100000)
        self.write([""] * 100001)
        with self.assertRaises(InvalidWorkload):
            validation.load_job(self.path)

    def test_item_size(self):
        self.write(["x" * 100001])
        with self.assertRaises(InvalidWorkload):
            validation.load_job(self.path)
