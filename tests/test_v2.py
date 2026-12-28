"""Release consistency and CSV boundaries across Engine and Data."""
from pathlib import Path
import unittest

import salt_ask
import salt_runtime
from salt_runtime.compute.engine import _partial, MAX_LINE
from salt_runtime.services.data import _number, _value, MAX_SAFE


class ReleaseTests(unittest.TestCase):
    def test_same_version_in_package_and_guide(self):
        root = Path(__file__).resolve().parents[1]
        version = salt_runtime.__version__
        self.assertIn(f'version = "{version}"', (root / "pyproject.toml").read_text())
        self.assertEqual(salt_ask.ask("what version is salt")["answer"],
                         f"SALT is version {version}.")

    def test_exact_cents(self):
        for raw, formatted in [(" 00001.2 ", "1.20"), ("0", "0.00"),
                               ("00.01", "0.01"), ("999999999999999.99", "999999999999999.99")]:
            self.assertEqual(_value(raw, "money"), formatted)
            self.assertEqual(_number(raw.strip(), "money"), int(formatted.replace(".", "")))

    def test_reject_noncanonical_money(self):
        for raw in ("-1", "+1", ".1", "1.", "1.123", "1.2.3", "1e3", "１.25",
                    "2.²", "1.٠", "1000000000000000", "1_000"):
            with self.subTest(raw=raw), self.assertRaisesRegex(ValueError, "invalid_money"):
                _number(raw, "money")

    def test_integer_limits(self):
        self.assertEqual(_number("-0", "uint"), 0)
        self.assertEqual(_number(str(-MAX_SAFE), "int"), -MAX_SAFE)
        self.assertEqual(_number(str(MAX_SAFE), "uint"), MAX_SAFE)
        for raw, kind in [("-1", "uint"), ("+1", "int"), ("١", "int"), ("-", "int"),
                          ("0" * 17, "uint"), (str(MAX_SAFE + 1), "int"), ("", "int")]:
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                _number(raw, kind)

    def test_limits_count_utf8_bytes(self):
        line = "é".encode() * ((MAX_LINE - 2) // 2) + b",7"
        for ending in (b"", b"\r\n", b"\n"):
            spec = (2, [(1, "uint")], None)
            self.assertEqual(_partial((line + ending, 2, spec))[1], 1)
            with self.assertRaisesRegex(ValueError, "64 KiB"):
                _partial((b"x" + line + ending, 2, spec))

    def test_streaming_csv_records(self):
        spec = (2, [(1, "money")], 0)
        result = _partial((b'"A,B",0.01\r\n"A,B", 1.2', 2, spec))
        self.assertEqual(result[0], {"A,B": [[2, 121, 1, 120]]})
        for bad in (b'"A\nB",1', b"a,1\rb,2", b"a,\x00", b"a,", b"\xff,1"):
            with self.assertRaises(ValueError):
                _partial((bad, 2, spec))
