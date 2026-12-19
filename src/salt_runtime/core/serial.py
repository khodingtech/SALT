"""SALT offline workload runner with configurable SQLite checkpoint batches."""
import argparse
from contextlib import closing
import json
import os
import sqlite3
import time
import sys

from ..shield.validation import OPERATIONS, load_job, integer, duration, MAX_ITEMS
from ..store.journal import full_sync
from ..store.schema import RESULTS
from .operations import identity, resolve
from ..errors import ExecutionError, cli_error


def execute(path, database="salt.db", max_items=None, crash_after=None, batch_size=1,
            adaptive=False, max_replay=99, target_checkpoint_ms=100):
    integer("batch_size", batch_size, high=MAX_ITEMS)
    integer("max_replay", max_replay, 0)
    duration("target_checkpoint_ms", target_checkpoint_ms, maximum=86400000)
    if max_items is not None:
        integer("max_items", max_items, 0)
    if crash_after is not None:
        integer("crash_after", crash_after)
    return _execute_job(load_job(path), database, max_items, crash_after, batch_size,
                        adaptive, max_replay, target_checkpoint_ms)


def _execute_job(job, database, max_items=None, crash_after=None, batch_size=1,
                 adaptive=False, max_replay=99, target_checkpoint_ms=100, *, _cancel=None):
    """Run a validated job with already checked execution limits."""
    fingerprint = identity(job)
    transform = resolve(job["operation"]).apply
    started = time.perf_counter()
    checkpoints = 0
    ceiling = min(MAX_ITEMS, max(1, max_replay)) if adaptive else batch_size
    current_batch = min(batch_size, ceiling)
    with closing(sqlite3.connect(database)) as db:
        full_sync(db)
        db.execute(RESULTS)
        # A complete resume can return the validated snapshot directly.
        read = "SELECT idx, result FROM results WHERE job=? ORDER BY idx"
        rows = db.execute(read, (fingerprint,)).fetchall()
        total = len(job["items"])
        for idx, value in rows:
            if type(idx) is not int or not 0 <= idx < total or type(value) is not str:
                raise ExecutionError("invalid_state", "invalid serial checkpoint")
        complete = len(rows) == total
        completed = set() if complete else {idx for idx, _ in rows}
        if not complete:
            rows.clear()
        pending = []
        newly_processed = 0
        for index, item in enumerate(() if complete else job["items"]):
            if _cancel is not None and _cancel.is_set():
                raise ExecutionError("cancelled", "step stopped")
            if index in completed:
                continue
            if max_items is not None and newly_processed >= max_items:
                break
            result = transform(item)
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
                        current_batch = min(ceiling, current_batch * 2)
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
        if not complete:
            rows = db.execute(read, (fingerprint,)).fetchall()
    return {"execution_id": "serial:" + fingerprint,
            "completed": len(rows), "total": len(job["items"]),
            "newly_processed": newly_processed, "results": [row[1] for row in rows],
            "telemetry": {"elapsed_seconds": round(time.perf_counter() - started, 6),
                          "checkpoints": checkpoints, "adaptive": adaptive,
                          "final_batch_size": current_batch,
                          "max_recompute_items": ceiling,
                          "max_uncommitted_items": ceiling}}


def main():
    parser = argparse.ArgumentParser(description="SALT offline workload runner")
    parser.add_argument("workload", help="Path to a .slt JSON workload")
    parser.add_argument("--db", default="salt.db", help="SQLite state file")
    parser.add_argument("--max-items", type=int, default=None)
    parser.add_argument("--crash-after", type=int, default=None, help="TEST ONLY: hard-exit after N processed items")
    parser.add_argument("--batch-size", type=int, default=1, help="SQLite checkpoint interval (default: 1)")
    parser.add_argument("--adaptive", action="store_true", help="Adapt checkpoint size within replay budget")
    parser.add_argument("--max-replay", type=int, default=99, help="Adaptive checkpoint cap (0 commits each item)")
    parser.add_argument("--target-checkpoint-ms", type=float, default=100, help="Adaptive checkpoint latency target")
    args = parser.parse_args()
    if args.batch_size < 1 or (args.max_items is not None and args.max_items < 0) or (args.crash_after is not None and args.crash_after < 1):
        parser.error("invalid batch size, max-items, or crash-after")
    if args.max_replay < 0 or args.target_checkpoint_ms <= 0:
        parser.error("invalid adaptive limits")
    print(json.dumps(execute(args.workload, args.db, args.max_items, args.crash_after,
                             args.batch_size, args.adaptive, args.max_replay, args.target_checkpoint_ms), indent=2))



def cli():
    try:
        main()
    except (ExecutionError, ValueError, OSError, sqlite3.Error) as error:
        print(cli_error(error), file=sys.stderr)
        sys.exit(2)
