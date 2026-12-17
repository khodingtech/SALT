"""SALT Runtime v0.1 — safe, offline, resumable batch processing."""
import argparse
from contextlib import closing
import hashlib
import json
import os
import sqlite3
from pathlib import Path

OPERATIONS = {"uppercase", "sha256"}

def load_job(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("version") != 1 or data.get("operation") not in OPERATIONS:
        raise ValueError("Unsupported SALT version or operation")
    if not isinstance(data.get("items"), list) or not all(isinstance(x, str) for x in data["items"]):
        raise ValueError("items must be a list of strings")
    if len(data["items"]) > 100000 or any(len(x) > 100000 for x in data["items"]):
        raise ValueError("Workload exceeds v0.1 limits")
    return data

def execute(path, database="salt.db", max_items=None, crash_after=None):
    if max_items is not None and max_items < 0:
        raise ValueError('max_items must be non-negative')
    if crash_after is not None and crash_after < 1:
        raise ValueError('crash_after must be positive')
    job = load_job(path)
    fingerprint = hashlib.sha256(json.dumps(job, sort_keys=True).encode()).hexdigest()
    with closing(sqlite3.connect(database)) as db:
        db.execute("CREATE TABLE IF NOT EXISTS results (job TEXT, idx INTEGER, result TEXT, PRIMARY KEY(job, idx))")
        done = 0
        for index, item in enumerate(job["items"]):
            if max_items is not None and done >= max_items:
                break
            result = item.upper() if job["operation"] == "uppercase" else hashlib.sha256(item.encode()).hexdigest()
            before = db.total_changes
            db.execute("INSERT OR IGNORE INTO results VALUES (?, ?, ?)", (fingerprint, index, result))
            db.commit()
            if db.total_changes > before:
                done += 1
                if crash_after is not None and done >= crash_after:
                    os._exit(77)  # deliberate hard process exit after committed checkpoint
        rows = db.execute("SELECT idx, result FROM results WHERE job=? ORDER BY idx", (fingerprint,)).fetchall()
    return {"completed": len(rows), "total": len(job["items"]), "newly_processed": done, "results": [r[1] for r in rows]}

def main():
    parser = argparse.ArgumentParser(description="SALT offline workload runner")
    parser.add_argument("workload", help="Path to a .slt JSON workload")
    parser.add_argument("--db", default="salt.db", help="SQLite state file")
    parser.add_argument("--max-items", type=int, default=None, help="Stop after N new items (for recovery tests)")
    parser.add_argument("--crash-after", type=int, default=None, help="TEST ONLY: hard-exit after N newly committed items")
    args = parser.parse_args()
    if args.max_items is not None and args.max_items < 0:
        parser.error("--max-items must be non-negative")
    print(json.dumps(execute(args.workload, args.db, args.max_items, args.crash_after), indent=2))

if __name__ == "__main__":
    main()
