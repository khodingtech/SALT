"""SALT offline workload runner with configurable SQLite checkpoint batches."""
import argparse
from contextlib import closing
import hashlib
import json
import os
import sqlite3
import time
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


def execute(path, database="salt.db", max_items=None, crash_after=None, batch_size=1,
            adaptive=False, max_replay=99, target_checkpoint_ms=100):
    if not isinstance(batch_size, int) or batch_size < 1:
        raise ValueError("batch_size must be a positive integer")
    if not isinstance(max_replay, int) or max_replay < 0:
        raise ValueError("max_replay must be a non-negative integer")
    if target_checkpoint_ms <= 0:
        raise ValueError("target_checkpoint_ms must be positive")
    if max_items is not None and max_items < 0:
        raise ValueError("max_items must be non-negative")
    if crash_after is not None and crash_after < 1:
        raise ValueError("crash_after must be positive")
    job = load_job(path)
    fingerprint = hashlib.sha256(json.dumps(job, sort_keys=True).encode()).hexdigest()
    started = time.perf_counter()
    checkpoints = 0
    current_batch = min(batch_size, max_replay + 1) if adaptive else batch_size
    with closing(sqlite3.connect(database)) as db:
        db.execute("CREATE TABLE IF NOT EXISTS results (job TEXT, idx INTEGER, result TEXT, PRIMARY KEY(job, idx))")
        # Fetch completed indices once; do not recompute completed transforms.
        completed = {row[0] for row in db.execute("SELECT idx FROM results WHERE job=?", (fingerprint,))}
        pending = []
        newly_processed = 0
        for index, item in enumerate(job["items"]):
            if index in completed:
                continue
            if max_items is not None and newly_processed >= max_items:
                break
            result = item.upper() if job["operation"] == "uppercase" else hashlib.sha256(item.encode()).hexdigest()
            pending.append((fingerprint, index, result))
            newly_processed += 1
            if len(pending) >= current_batch:
                checkpoint_start = time.perf_counter()
                db.executemany("INSERT OR IGNORE INTO results VALUES (?, ?, ?)", pending)
                db.commit()
                checkpoints += 1
                checkpoint_ms = (time.perf_counter() - checkpoint_start) * 1000
                pending.clear()
                if adaptive:
                    if checkpoint_ms < target_checkpoint_ms * 0.5:
                        current_batch = min(max_replay + 1, current_batch * 2)
                    elif checkpoint_ms > target_checkpoint_ms * 1.5:
                        current_batch = max(1, current_batch // 2)
            # Test-only fault injection occurs after processing this item.
            # Uncommitted items in pending are deliberately lost on hard exit.
            if crash_after is not None and newly_processed >= crash_after:
                os._exit(77)
        if pending:
            db.executemany("INSERT OR IGNORE INTO results VALUES (?, ?, ?)", pending)
            db.commit()
            checkpoints += 1
        rows = db.execute("SELECT idx, result FROM results WHERE job=? ORDER BY idx", (fingerprint,)).fetchall()
    return {"completed": len(rows), "total": len(job["items"]),
            "newly_processed": newly_processed, "results": [row[1] for row in rows],
            "telemetry": {"elapsed_seconds": round(time.perf_counter() - started, 6),
                          "checkpoints": checkpoints, "adaptive": adaptive,
                          "final_batch_size": current_batch,
                          "max_uncommitted_items": max_replay if adaptive else batch_size - 1}}


def main():
    parser = argparse.ArgumentParser(description="SALT offline workload runner")
    parser.add_argument("workload", help="Path to a .slt JSON workload")
    parser.add_argument("--db", default="salt.db", help="SQLite state file")
    parser.add_argument("--max-items", type=int, default=None)
    parser.add_argument("--crash-after", type=int, default=None, help="TEST ONLY: hard-exit after N processed items")
    parser.add_argument("--batch-size", type=int, default=1, help="SQLite checkpoint interval (default: 1)")
    parser.add_argument("--adaptive", action="store_true", help="Adapt checkpoint size within replay budget")
    parser.add_argument("--max-replay", type=int, default=99, help="Maximum uncommitted items in adaptive mode")
    parser.add_argument("--target-checkpoint-ms", type=float, default=100, help="Adaptive checkpoint latency target")
    args = parser.parse_args()
    if args.batch_size < 1 or (args.max_items is not None and args.max_items < 0) or (args.crash_after is not None and args.crash_after < 1):
        parser.error("invalid batch size, max-items, or crash-after")
    if args.max_replay < 0 or args.target_checkpoint_ms <= 0:
        parser.error("invalid adaptive limits")
    print(json.dumps(execute(args.workload, args.db, args.max_items, args.crash_after,
                             args.batch_size, args.adaptive, args.max_replay, args.target_checkpoint_ms), indent=2))


if __name__ == "__main__":
    main()
