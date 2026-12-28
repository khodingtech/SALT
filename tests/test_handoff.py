"""Test the two example apps in separate processes, using the local library."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "handoff"


class IntegrationChecks(unittest.TestCase):
    def execute(self, source):
        subprocess.run([sys.executable, "-B", "-c", source], cwd=EXAMPLE, check=True, timeout=30)

    def test_five_days_recovery_and_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            raw = subprocess.check_output([sys.executable, "-B", str(EXAMPLE / "validate.py")],
                                          cwd=tmp, timeout=90)
            self.assertEqual(list(Path(tmp).iterdir()), [])
        report = json.loads(raw)
        self.assertEqual((report["total"], report["orders"]), ("8425.50", 11))
        self.assertEqual([r["day"] for r in report["days"] if r["recovered"]], [3])
        self.assertEqual(report["checkpoint_pending"], 2)
        self.assertEqual((report["extra_receipts"], report["pending"]), (0, 0))
        self.assertEqual({b["group"]: b["value"] for b in report["branches"]},
                         {"Acornhoek": "4375.00", "Polokwane": "4050.50"})
        self.execute("""
import json
from report import render
page = render(json.loads(%r))
assert page.count('R8,425.50') == 3 and 'Restarted' in page
assert '@TOTAL@' not in page
""" % raw)

    def test_bad_row_cannot_reach_accounts(self):
        self.execute("""
from common import *
from tempfile import TemporaryDirectory
with TemporaryDirectory() as tmp:
    c = Connect.load(setup(Path(tmp)))
    row = dict(id="x", branch="A", sales="500")
    try:
        post(c, 'shop', 'orders', 'day-1', [row, dict(row, id='y', sales='bad')])
    except RuntimeError as err:
        assert 'batch_rejected' in str(err)
    else:
        raise AssertionError("Accepted invalid delivery")
    assert c.call('shop','data.rows',dataset='orders') == []
    assert c.relay('shop','accounts','orders')['delivered'] == 0
""")

    def test_mismatch_stays_pending(self):
        self.execute("""
from common import *
from shop import verify
from tempfile import TemporaryDirectory
with TemporaryDirectory() as tmp:
    c = Connect.load(setup(Path(tmp)))
    c.call('shop','events.publish',topic='relay/accounts/receipts',
           event_id='mismatch',payload={'delivery':'day-1','records':[]})
    try:
        verify(c, 'day-1', [dict(id="x", branch="A", sales="500")])
    except RuntimeError as err:
        assert 'mismatch' in str(err)
    else:
        raise AssertionError("Acknowledged an incorrect receipt")
    assert len(c.call('shop','events.pending')) == 1
""")
