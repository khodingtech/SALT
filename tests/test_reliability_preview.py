"""End-to-end checks for the founder audit cases, all on disposable data."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import salt_services
from salt_runtime import SALT, ExecutionError
from salt_runtime.services.automate import Automate
from salt_runtime.services.structure import template

HEADER = b"id,branch,sales,units\n"
FIRST = b"001,Acornhoek,1000,1\n"
BAD = b"002,Acornhoek,broken,1\n"
NEXT = b"003,Polokwane,200,1\n"


class ReliabilityPreview(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.app = SALT(self.folder / "sample")
        self.worker = Automate(self.folder)
        self.inbox = self.worker.connectors

    def test_skip_mixed_delivery_and_correct(self):
        self.worker.create("shop", *template("business"), inbox=True)
        self.inbox.upload("shop", "bad.csv", HEADER + FIRST + BAD)
        self.inbox.upload("shop", "good.csv", HEADER + NEXT)
        self.worker.tick()
        failed = self.inbox.receipt("shop", "file.bad.csv")
        self.assertEqual(failed["error"], "batch_rejected")
        self.assertEqual(json.loads(failed["preview"]),
                         {"record": 2, "field": "sales", "reason": "invalid_money"})
        worker = Automate(self.folder)
        worker.control("shop", "skip")
        self.assertEqual(worker.tick(), 1)
        result = json.loads(worker.view("shop")["preview"])
        self.assertEqual(result["values"], [dict(group="Polokwane", count=1, value="200.00")])
        self.assertEqual(result["rejected_inputs"], 0)
        worker.connectors.upload("shop", "fixed.csv", HEADER + FIRST.replace(b"1000", b"50"))
        worker.tick()
        self.assertEqual(worker._app("shop").data.answer("orders", "total sales")
                         ["values"][0]["value"], "250.00")

    def test_guarded_legacy_plan_protects_whole_import(self):
        plan, inputs = template("business")
        del plan["steps"][0]["params"]["atomic"]
        inputs["records"][-1]["sales"] = "wrong"
        result = self.app.pipeline(plan, inputs)
        self.assertEqual(result["error"], "batch_rejected")
        self.assertNotIn("atomic", plan["steps"][0]["params"])
        inputs["records"][0]["sales"] = "2000"
        inputs["records"][-1]["sales"] = "1"
        self.assertEqual(self.app.pipeline(plan, inputs)["output"]["values"][0]["value"], "2001.00")

    def test_atomic_rollback_across_batches_and_replay(self):
        data = self.app.data
        opts = dict(key="id", schema=dict(id="text", sales="money"), atomic=True)
        initial = "id,sales\nold,50\n"
        before = data.import_csv("sales", initial, **opts)
        rows = "id,sales\n" + "".join(f"{i},1\n" for i in range(220))
        with self.assertRaises(ExecutionError) as error:
            data.import_csv("sales", rows + "old,2\n", **opts)
        self.assertEqual(error.exception.counts["record"], 221)
        self.assertEqual(error.exception.counts["reason"], "key_conflict")
        self.assertEqual(data.answer("sales", "total sales")["values"][0]["value"], "50.00")
        self.assertEqual(data.import_csv("sales", rows, **opts)["inserted"], 220)
        replay = data.import_csv("sales", initial, **opts)
        self.assertEqual(replay["import_id"], before["import_id"])
        self.assertEqual(replay["newly_processed"], 0)
        with self.assertRaises(ValueError):
            data.import_csv("sales", rows, max_batches=1, **opts)

    def test_partial_checkpoint_cannot_certify_atomic_delivery(self):
        opts = dict(key="id", schema=dict(id="text", sales="money"))
        raw = "id,sales\na,1\nb,2\nc,bad"
        data = self.app.data
        first = data.import_csv("sales", raw, batch_size=1, max_batches=1, **opts)
        with self.assertRaises(ExecutionError):
            data.import_csv("sales", raw, atomic=True, **opts)
        self.assertEqual(data.status(first["import_id"])["processed"], 1)
        self.assertEqual(len(data.rows("sales")), 1)
        self.assertEqual(data.import_csv("sales", raw, **opts)["rejected"], 1)

    def test_malformed_flag_never_writes(self):
        plan, values = template("machine")
        missing = dict(values)
        del missing["fault"]
        for inputs in [missing] + [dict(values, fault=f) for f in ["true", "false", 1, 0, None, []]]:
            for dry in (True, False):
                with self.subTest(inputs=inputs, dry=dry):
                    result = self.app.pipeline(plan, inputs, dry_run=dry)
                    self.assertFalse(result["ok"])
                    self.assertEqual(result["issue"]["field"], "inputs.fault")
                    self.assertEqual(result["steps"], [])
                    self.assertFalse(self.app.folder.exists())

    def test_only_active_alert_requires_event_id(self):
        plan, inputs = template("machine")
        del inputs["event_id"]
        self.assertEqual(self.app.pipeline(plan, inputs)["error"], "invalid_input")
        self.assertFalse(self.app.folder.exists())
        self.assertTrue(self.app.pipeline(plan, dict(inputs, fault=False))["ok"])

    def test_event_delivery_rejects_text_flag_before_state(self):
        plan, values = template("machine")
        self.worker.create("pump", plan, values, inbox=True)
        self.inbox.submit("pump", "first", dict(values, fault="true"))
        self.worker.tick()
        self.assertEqual(self.inbox.receipt("pump", "api.first")["error"], "invalid_boolean")
        self.assertIsNone(self.worker._app("pump").state.get("pump-01"))
        self.assertFalse(self.worker._app("pump").events.pending())

    def test_file_conflict_survives_restart_and_allows_other_delivery(self):
        self.worker.create("shop", *template("business"), inbox=True)
        path = self.inbox.folder("shop") / "daily.csv"
        path.write_bytes(HEADER + FIRST)
        self.assertEqual(self.worker.tick(), 1)
        with patch.object(self.inbox, "upload", side_effect=AssertionError):
            self.assertEqual(self.worker.tick(), 0)
        path.write_bytes(HEADER + NEXT)
        self.assertEqual(self.worker.tick(), 0)
        self.assertIn("daily.csv", self.worker.view("shop")["inbox"]["warning"])
        worker = Automate(self.folder)
        path.with_name("another.csv").write_bytes(HEADER + NEXT)
        self.assertEqual(worker.tick(), 1)
        self.assertIn("new filename", worker.view("shop")["inbox"]["warning"])
        path.unlink()
        self.assertEqual(worker.tick(), 0)
        self.assertIsNone(worker.view("shop")["inbox"]["warning"])
        self.assertEqual(worker._app("shop").data.answer("orders", "total sales")
                         ["values"][0]["value"], "1200.00")

    def test_explicit_counting_rules(self):
        path = self.folder / "all.csv"
        path.write_bytes(HEADER + FIRST + FIRST)
        raw = self.app.engine.summarize_csv(path, {"sales": "money"}, workers=1)
        self.assertEqual(raw["counting"], "all_rows")
        self.assertEqual(raw["results"]["sales"][0]["total"], "2000.00")
        plan, inputs = template("business")
        inputs["records"] = [dict(id="001", branch="Acornhoek", sales="1000", units=1)] * 2
        for _ in range(2):
            result = self.app.pipeline(plan, inputs)["output"]
            self.assertEqual(result["counting"], "unique_keys")
            self.assertEqual(result["duplicates"], 1)
            self.assertEqual(result["values"][0]["value"], "1000.00")
            self.assertIn("Duplicate", result["answer"])

    def test_stopped_copy_preserves_receipts(self):
        self.worker.create("shop", *template("business"), inbox=True)
        self.inbox.upload("shop", "first.csv", HEADER + FIRST)
        self.worker.tick()
        copy = self.folder / "restored"
        shutil.copytree(self.worker.root, copy / "salt-automate")
        worker = Automate(copy)
        self.assertFalse(worker.connectors.upload("shop", "first.csv", HEADER + FIRST)["created"])
        worker.connectors.upload("shop", "next.csv", HEADER + NEXT)
        self.assertEqual(worker.tick(), 1)
        self.assertEqual(worker.tick(), 0)
        self.assertEqual(worker._app("shop").data.answer("orders", "total sales")
                         ["values"][0]["value"], "1200.00")

    def test_guide_audit_questions(self):
        for question, target in [
            ("Where can I see the health of my apps?", "monitor"),
            ("How do I summarise a million orders in a CSV?", "engine"),
            ("Can I use this without internet access?", "offline"),
            ("My laptop lost power. How do I continue my job?", "resume"),
            ("Can I make a new project from a template?", "structure"),
            ("How do I set up a folder that watches for new files?", "connectors"),
            ("Who won yesterday's football match?", None),
            ("Which car is best for my budget?", None),
        ]:
            self.assertEqual(self.app.ask(question)["topic"], target, question)
