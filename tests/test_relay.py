"""Contracts for the local transfer CLI, retry behavior and offline reports."""
from contextlib import redirect_stdout, redirect_stderr, closing
from io import StringIO
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit
from urllib.request import url2pathname

import salt_kit
from salt_runtime import Connect, SALT, ConflictError
from salt_runtime.services.storage import Events


class RelayTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "shop example"
        salt_kit.init(self.root)
        self.project = self.root / "salt.json"
        self.router = Connect.load(self.project)
        self.shop = SALT(self.root / "var" / "shop")
        self.desk = SALT(self.root / "var" / "desk")
        self.args = ("relay", str(self.project), "shop", "desk", "stock")

    def invoke(self, *args):
        output = StringIO()
        with patch("sys.argv", ["salt-kit", *args]), redirect_stdout(output), redirect_stderr(StringIO()):
            salt_kit.cli()
        return output.getvalue()

    def seed(self, n):
        self.shop.events.publish_many([dict(event_id=f"secret-{i}", topic="stock",
                                             payload={"private": i}) for i in range(n)])

    def test_preview_only(self):
        self.assertEqual(json.loads(self.invoke(*self.args))["ready"], 0)
        self.assertFalse(self.shop.folder.exists())
        self.seed(3)
        self.shop.events.publish("other", "unrelated", 0)
        db = self.shop.folder / "app.db"
        before = db.read_bytes()
        raw = self.invoke(*self.args, "--limit", "2")
        self.assertNotIn("private", raw)
        self.assertNotIn("secret", raw)
        self.assertEqual(json.loads(raw), dict(preview=True, ready=2, limit=2, source="shop",
                                               destination="desk", destination_topic="relay/shop/stock"))
        self.assertEqual(before, db.read_bytes())
        self.assertFalse(self.desk.folder.exists())
        self.assertEqual(json.loads(self.invoke(*self.args))["ready"], 3)
        with self.assertRaises(SystemExit):
            self.invoke(*self.args, "--se")
        self.assertFalse(self.desk.folder.exists())

    def test_permissions_and_validation(self):
        other = self.router.register("blocked", self.root/"nothing", methods=[])
        for args in [("shop", "blocked", "stock"), ("blocked", "desk", "stock"),
                     ("shop", "shop", "stock"), ("other", "desk", "stock"),
                     ("shop", "desk", "relay/a/b"), ("shop", "desk", "x"*160)]:
            for action in (other.relay, other.preview_relay):
                with self.assertRaises(ValueError):
                    action(*args)
        for limit in (0, True, 51, "1"):
            with self.assertRaises(ValueError):
                other.preview_relay("shop", "desk", "stock", limit=limit)
        self.assertFalse(self.shop.folder.exists())
        self.assertFalse(self.desk.folder.exists())

    def test_bad_source(self):
        self.shop.folder.mkdir()
        db = self.shop.folder / "app.db"
        db.write_bytes(b"invalid")
        with self.assertRaises(SystemExit):
            self.invoke(*self.args)
        self.assertEqual(db.read_bytes(), b"invalid")
        self.assertFalse(self.desk.folder.exists())

    def test_one_ack_and_bounded_transfer(self):
        self.seed(51)
        with patch.object(Events, "_ack_many", autospec=True, side_effect=Events._ack_many) as ack:
            result = json.loads(self.invoke(*self.args, "--limit", "50", "--send"))
            self.assertEqual(ack.call_count, 1)
        self.assertEqual(result, dict(preview=False, delivered=50, created=50, acknowledged=50))
        self.assertEqual(json.loads(self.invoke(*self.args))["ready"], 1)
        received = self.desk.events.pending(limit=50)
        self.assertEqual([e["payload"]["private"] for e in received], list(range(50)))
        self.assertEqual(self.shop.events.pending()[0]["event_id"], "secret-50")

    def test_failed_ack_rolls_back_whole_batch_and_retry_reuses_copies(self):
        self.seed(4)
        db = self.shop.folder / "app.db"
        with closing(sqlite3.connect(db)) as conn:
            conn.execute("""CREATE TRIGGER stop_ack BEFORE UPDATE ON events
                WHEN OLD.event_id='secret-2' BEGIN SELECT RAISE(ABORT, 'stop'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.router.relay("shop", "desk", "stock")
        self.assertEqual(len(self.shop.events.pending()), 4)
        self.assertEqual(len(self.desk.events.pending()), 4)
        with closing(sqlite3.connect(db)) as conn:
            conn.execute("DROP TRIGGER stop_ack")
        result = self.router.relay("shop", "desk", "stock")
        self.assertEqual(result, dict(delivered=4, created=0, acknowledged=4))
        self.assertEqual(self.shop.events.pending(), [])
        self.assertEqual(len(self.desk.events.pending()), 4)

    def test_destination_failure_preserves_source(self):
        self.seed(2)
        with patch.object(Events, "publish_many", side_effect=ConflictError("conflict")):
            with self.assertRaises(ConflictError):
                self.router.relay("shop", "desk", "stock")
        self.assertEqual(len(self.shop.events.pending()), 2)

    def test_report_permissions_and_alerts(self):
        self.seed(1)
        self.router.register("quiet", self.root / "disabled", methods=["state.get"])
        methods = self.router.permissions()
        page = salt_kit.html_report(self.router.monitor(pending_limit=1), permissions=methods)
        for value in ("Monitoring off", "quiet", "state.get", "receiving app", "Connect permissions"):
            self.assertIn(value, page)
        for value in ("secret", "private", "state.put", str(self.root), "<script", "shop-handbook"):
            self.assertNotIn(value, page)
        self.assertFalse((self.root / "disabled").exists())
        methods["quiet"].append("state.put")
        with self.assertRaises(ValueError):
            self.router.call("quiet", "state.put", key="x", value=1)

    def test_demo_opens_local_file(self):
        with patch("webbrowser.open", return_value=True) as opened:
            self.invoke("demo", "--open")
        url = urlsplit(opened.call_args.args[0])
        self.assertEqual(url.scheme, "file")
        path = Path(url2pathname(url.path))
        self.addCleanup(path.unlink)
        page = path.read_text(encoding="utf-8")
        for value in ("fictional data", "Brush", "Shop → Desk", "shop-handbook", "rag.answer"):
            self.assertIn(value, page)
        dest = self.root / "already.html"
        dest.write_text("keep")
        with self.assertRaises(SystemExit):
            self.invoke("demo", "--html", str(dest))
        self.assertEqual(dest.read_text(), "keep")
