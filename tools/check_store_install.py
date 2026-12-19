"""Verify a real v0.6 migration using a separately installed Store wheel."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

from salt_runtime import execute, orchestrate
from salt_runtime.store import Store


def check(baseline):
    job = baseline / "examples" / "hello.slt"
    expected = ["ACORNHOEK", "KHODING TECHNOLOGIES", "SALT"]
    with tempfile.TemporaryDirectory() as folder:
        db = Path(folder) / "legacy state.db"

        def legacy(path, *args):
            return json.loads(subprocess.check_output(
                [sys.executable, str(baseline / "salt.py"), str(job), "--db", str(path), *args],
                cwd=folder, timeout=60))

        assert legacy(db, "--max-items", "1")["completed"] == 1
        store = Store(db)
        assert store.verify() == 1 and store.migration_backup is not None
        report = execute(job, db)
        assert report["newly_processed"] == 2 and report["results"] == expected
        assert orchestrate(job, db, workers=2)["results"] == expected
        events = store.events(pending=True)
        assert len(events) == 5
        assert store.acknowledge(events[0]["event_id"])
        snapshot = store.backup(Path(folder) / "snapshot.db")
        restored = Store(Store.restore(snapshot, Path(folder) / "restored.db"))
        assert restored.events() == store.events()
        assert restored.events(pending=True) == events[1:]
        old = Store.restore(store.migration_backup, Path(folder) / "rollback.db")
        with closing(sqlite3.connect(old)) as conn:
            assert conn.execute("PRAGMA user_version").fetchone() == (0,)
        report = legacy(old)
        assert report["newly_processed"] == 2 and report["results"] == expected
        print("::notice::Installed Store passed migration, resume, five events, acknowledgment, restore and v0.6 rollback")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path, help="Trusted v0.6 source directory")
    check(parser.parse_args().baseline.resolve(strict=True))
