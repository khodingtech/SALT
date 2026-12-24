"""The guide must remain local, read only and grounded in the checkout."""
import http.client
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

import salt_ask as guide
import salt_studio
from tools.ask_examples import EXAMPLES

ROOT = Path(__file__).resolve().parents[1]


class AskTests(unittest.TestCase):
    def test_sources_and_decoded_answers(self):
        model, _ = guide._load()
        self.assertEqual(len(EXAMPLES), len(model["passages"]))
        for i, (topic, path, start, end, target, prompts) in enumerate(EXAMPLES):
            with self.subTest(topic=topic):
                lines = (ROOT / path).read_text(encoding="utf-8").splitlines()
                result = guide.ask(prompts.split("|")[0])
                self.assertEqual(result["topic"], topic)
                self.assertEqual(result["source"], f"{path}#L{start}-L{end}")
                self.assertEqual(result["excerpt"], "\n".join(lines[start-1:end]))
                self.assertEqual(guide.decode(model["net"], i), target)
                self.assertEqual(result["answer"], target)
                self.assertEqual(model["passages"][i]["queries"], prompts.split("|"))

    def test_demo_questions(self):
        for question, topic in [("What is SALT?", "purpose"),
                                ("How do I resume after a power cut?", "resume"),
                                ("How many workers on 8 GB RAM?", "memory"),
                                ("How do I make a backup?", "backup"),
                                ("Can I continue after load shedding?", "resume")]:
            self.assertEqual(guide.ask(question)["topic"], topic)

    def test_unsupported(self):
        for question in ("What is the weather?", "What is salt made of?",
                         "Delete all my jobs", "!!!", "How much salt should I put in soup?"):
            self.assertIsNone(guide.ask(question)["source"])

    def test_bad_questions(self):
        for value in ("", None, [], "  ", 1, "x"*321):
            with self.assertRaises(ValueError):
                guide.ask(value)

    def test_unverified_generation_falls_back_to_source(self):
        with patch.object(guide, "decode", return_value="invented answer"):
            result = guide.ask("What is SALT?")
            self.assertEqual(result["answer"], result["excerpt"])
            self.assertIn("Khoding", result["answer"])

    def test_no_network_or_database(self):
        guide._load.cache_clear()
        with patch("socket.socket", side_effect=AssertionError), \
                patch("sqlite3.connect", side_effect=AssertionError):
            self.assertEqual(guide.ask("How to open Studio?")["topic"], "studio")

    def test_model_size_and_cli_from_other_folder(self):
        self.assertLess(guide.MODEL.stat().st_size, 512 * 1024)
        with tempfile.TemporaryDirectory() as temp:
            out = subprocess.check_output([sys.executable, "-B", str(ROOT / "salt_ask.py"),
                                           "--json", "How do I run tests?"], cwd=temp, timeout=15)
            self.assertEqual(json.loads(out)["topic"], "tests")
            self.assertEqual(list(Path(temp).iterdir()), [])

    def test_studio_access_and_isolation(self):
        with tempfile.TemporaryDirectory() as temp:
            model = salt_studio.Studio(temp, Path(temp) / "live.db")
            with salt_studio.serve(model) as server:
                thread = threading.Thread(target=server.serve_forever)
                thread.start()

                def post(question, token):
                    conn = http.client.HTTPConnection(server.host, timeout=5)
                    try:
                        headers = {"Content-Type": "application/json",
                                   "Origin": "http://" + server.host,
                                   "Authorization": "Bearer " + token}
                        conn.request("POST", "/ask", json.dumps({"question": question}), headers)
                        response = conn.getresponse()
                        return response.status, json.loads(response.read())
                    finally:
                        conn.close()

                try:
                    self.assertEqual(post("What is SALT?", "bad")[0], 403)
                    self.assertEqual(post(["bad"], server.token)[0], 400)
                    status, answer = post("How do I launch Studio?", server.token)
                    self.assertEqual((status, answer["topic"]), (200, "studio"))
                    self.assertEqual(list(Path(temp).iterdir()), [])
                finally:
                    server.shutdown()
                    thread.join(5)
