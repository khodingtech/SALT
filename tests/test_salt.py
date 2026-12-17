import json
import tempfile
import unittest
from pathlib import Path
from salt import execute, load_job

class SaltTests(unittest.TestCase):
    def test_resume_without_duplicates(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "job.slt"
            db = str(Path(folder) / "state.db")
            path.write_text(json.dumps({"version": 1, "operation": "uppercase", "items": ["one", "two", "three"]}))
            first = execute(path, db, max_items=1)
            self.assertEqual(first["completed"], 1)
            second = execute(path, db)
            self.assertEqual(second["completed"], 3)
            self.assertEqual(second["results"], ["ONE", "TWO", "THREE"])
            third = execute(path, db)
            self.assertEqual(third["newly_processed"], 0)

    def test_reject_unsupported_operation(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bad.slt"
            path.write_text(json.dumps({"version": 1, "operation": "shell", "items": ["whoami"]}))
            with self.assertRaises(ValueError):
                load_job(path)

if __name__ == "__main__":
    unittest.main()
