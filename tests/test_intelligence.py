from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import salt_ask
from benchmark_ask import CASES
from salt_runtime import SALT
from salt_runtime.services.structure import template, create, execute


class IntelligenceTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.app = SALT(self.root / "app")

    def test_guide_regression(self):
        for question, expected in CASES:
            with self.subTest(question=question):
                self.assertEqual(self.app.ask(question)["topic"], expected)

    def test_all_training_queries_route_uniquely(self):
        model, index = salt_ask._load()
        for n, topic in enumerate(model["passages"]):
            for query in topic["queries"]:
                self.assertEqual(salt_ask.retrieve(query, index), n, query)

    def test_suggestions_are_read_only(self):
        with patch("socket.socket", side_effect=AssertionError), patch("sqlite3.connect", side_effect=AssertionError):
            for question, expected in [("Which template handles a machine fault?", "machine"),
                                       ("I want to compare branch sales", "business"),
                                       ("How can I search my own documents?", "documents")]:
                self.assertEqual(self.app.ask(question)["workflow"], expected)
            self.assertNotIn("workflow",self.app.ask("What is SALT?"))
            for question in ["Calculate my tax bill", "How much money is in my bank account?",
                             "What is the weather forecast?"]:
                self.assertIsNone(self.app.ask(question)["topic"])
        self.assertFalse(self.app.folder.exists())

    def test_guide_paraphrases(self):
        cases = [
            ("Can SALT help me process massive CSV exports?", "engine"),
            ("How can my teams connect Excel files to an inbox?", "connectors"),
            ("I'd like to find a line in a handbook", "documents"),
            ("I need a workflow for comparing sales across shops", "business"),
            ("Help me with an alert when a pump has a fault", "machine"),
            ("How can I register local products?", "connect"),
            ("How can I see the health of my databases?", "monitor"),
            ("Does your app work while offline?", "offline"),
            ("How do I set up a workflow timer?", "automate"),
            ("Will SALT make me a millionaire?", None),
            ("Predict tomorrow's sales for me", None),
            ("What is the weather in Polokwane?", None),
        ]
        for question, expected in cases:
            with self.subTest(question=question):
                self.assertEqual(self.app.ask(question)["topic"], expected)

    def test_document_starter(self):
        root = self.root / "project"
        create(root,"documents")
        result = execute(root/"salt.json","app",root/"pipelines/main.json",root/"inputs/sample.json")
        self.assertTrue(result["ok"])
        output = result["output"]
        self.assertEqual(output["answer"],"Stock is checked on Fridays.")
        self.assertEqual(output["citations"],[{"source":"shop-handbook","part":1}])

    def test_answer_strict_numbers_and_entities(self):
        rag = self.app.rag
        rag.index("shop", "Pump returns require a receipt within 14 days. Shoes are sold on Mondays.")
        for q in ["Pump returns within 45 days?", "Laptop returns require a receipt?",
                  "Do pump returns require a passport?", "When are pumps sold?", "What is it?"]:
            answer = rag.answer(q)
            self.assertIsNone(answer["answer"], q)
            self.assertFalse(answer["citations"])
        self.assertIn("14 days",rag.answer("Pump return within 14 days?")["answer"])

    def test_answer_prioritizes_supported_sentence(self):
        rag = self.app.rag
        rag.index("a", "Pump repair. Bookings required.")
        rag.index("b", "Pump repairs require bookings and a receipt.")
        result = rag.answer("Do pump repairs require bookings?",limit=1)
        self.assertEqual(len(result["context"]),1)
        self.assertEqual(result["context"][0]["source"],"b")
        self.assertEqual(result["citations"][0]["source"],"b")
        self.assertIsNone(rag.answer("pump repairs",collection="private")["answer"])

    def test_plural_lookup_without_reindex(self):
        rag = self.app.rag
        rag.index("guide","Batteries require careful storage.")
        before = rag.vectors()
        self.assertEqual(rag.answer("Battery?")["answer"],"Batteries require careful storage.")
        self.assertEqual(rag.vectors(),before)

    def test_sales_and_filters(self):
        self.app.pipeline(*template("business"))
        for q, expected in [("How much did we sell in ACORNHOEK?", "2100.50"),
                            ("Average sales in Polokwane", "1800.0000"),
                            ("Which branch sold the least?", "1800.00"),
                            ("Which branch had the most sales?", "2100.50"),
                            ("How many orders in Acornhoek?", 2)]:
            result = self.app.data.answer("orders", q)
            self.assertEqual(result["values"][0]["value"],expected)
        result = self.app.data.answer("orders","How many orders per branch?")
        self.assertEqual([x["value"] for x in result["values"]],[2,1])
        for q in ["How many invoices?", "Total sales in London", "Total sales by branch in Paris",
                  "Total sales in Acornhoek yesterday", "How much did we sell last year?"]:
            with self.assertRaises(ValueError):
                self.app.data.answer("orders",q)

    def test_counts_on_text_only_and_ambiguous_locations(self):
        self.app.data.import_records("items",[dict(id="a",branch="West"),dict(id="b",branch="west")],
                                     schema=dict(id="text",branch="text"),key="id")
        self.assertEqual(len(self.app.data.answer("items","Count rows by branch")["values"]),2)
        with self.assertRaises(ValueError):
            self.app.data.answer("items","Count rows in west")
