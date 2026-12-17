"""SALT v0.4: SQLite-backed, multi-process task claims and lease recovery.

Only deterministic, side-effect-free operations are supported. Claims are leases,
not a promise of exactly-once computation.
"""
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time
import uuid

from salt import load_job

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    job TEXT NOT NULL,
    idx INTEGER NOT NULL,
    input TEXT NOT NULL,
    operation TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    owner TEXT,
    token TEXT,
    lease_until REAL,
    result TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(job, idx)
);
CREATE INDEX IF NOT EXISTS tasks_claimable ON tasks(job, status, lease_until);
"""

def connect(path):
    db = sqlite3.connect(str(path), timeout=30, isolation_level=None)
    db.execute("PRAGMA busy_timeout=30000")
    return db

def identity(job):
    return hashlib.sha256(json.dumps(job, sort_keys=True).encode()).hexdigest()

def initialize(workload, database):
    job = load_job(workload)
    key = identity(job)
    with closing(connect(database)) as db:
        db.executescript(SCHEMA)
        db.execute("BEGIN IMMEDIATE")
        try:
            db.executemany(
                "INSERT OR IGNORE INTO tasks(job,idx,input,operation) VALUES (?,?,?,?)",
                ((key, i, item, job["operation"]) for i, item in enumerate(job["items"]))
            )
            db.commit()
        except BaseException:
            db.rollback()
            raise
    return key, len(job["items"])

def claim(db, job, owner, lease_seconds):
    now = time.time()
    db.execute("BEGIN IMMEDIATE")
    try:
        row = db.execute(
            """SELECT idx,input,operation FROM tasks
               WHERE job=? AND (status='pending'
                 OR (status='claimed' AND lease_until<=?))
               ORDER BY idx LIMIT 1""", (job, now)
        ).fetchone()
        if row is None:
            db.commit()
            return None
        idx, item, operation = row
        token = uuid.uuid4().hex
        db.execute(
            """UPDATE tasks SET status='claimed',owner=?,token=?,lease_until=?,
               attempts=attempts+1 WHERE job=? AND idx=?""",
            (owner, token, now + lease_seconds, job, idx)
        )
        db.commit()
        return idx, item, operation, token
    except BaseException:
        db.rollback()
        raise

def finish(db, job, idx, owner, token, value):
    # Atomic fencing: a stale worker cannot overwrite a renewed claim.
    cursor = db.execute(
        """UPDATE tasks SET status='done',result=?,owner=NULL,token=NULL,
           lease_until=NULL WHERE job=? AND idx=? AND status='claimed'
           AND owner=? AND token=? AND lease_until>?""",
        (value, job, idx, owner, token, time.time())
    )
    return cursor.rowcount == 1

def stats(db, job):
    rows = dict(db.execute(
        "SELECT status,COUNT(*) FROM tasks WHERE job=? GROUP BY status", (job,)
    ))
    return {"completed": rows.get("done", 0),
            "claimed": rows.get("claimed", 0),
            "pending": rows.get("pending", 0),
            "total": sum(rows.values())}

def run_worker(database, job, lease_seconds=30, poll_seconds=0.05,
               idle_timeout=60, crash_after_claim=False, work_delay=0):
    if lease_seconds <= 0 or poll_seconds <= 0 or idle_timeout <= 0 or work_delay < 0:
        raise ValueError("invalid lease, polling, timeout, or delay")
    owner = uuid.uuid4().hex
    processed = 0
    stale = 0
    idle_since = time.monotonic()
    with closing(connect(database)) as db:
        while True:
            task = claim(db, job, owner, lease_seconds)
            if task is None:
                state = stats(db, job)
                if state["completed"] == state["total"]:
                    return {"worker": owner, "processed": processed, "stale": stale, **state}
                if time.monotonic() - idle_since >= idle_timeout:
                    raise TimeoutError("worker idle timeout waiting for unfinished claims")
                time.sleep(poll_seconds)
                continue
            idle_since = time.monotonic()
            idx, item, operation, token = task
            if crash_after_claim:
                os._exit(77)
            if work_delay:
                time.sleep(work_delay)
            value = item.upper() if operation == "uppercase" else hashlib.sha256(item.encode()).hexdigest()
            if finish(db, job, idx, owner, token, value):
                processed += 1
            else:
                stale += 1

def results(database, job):
    with closing(connect(database)) as db:
        state = stats(db, job)
        values = db.execute(
            "SELECT idx,result,attempts FROM tasks WHERE job=? ORDER BY idx", (job,)
        ).fetchall()
        return {**state, "results": [row[1] for row in values],
                "attempts": sum(row[2] for row in values)}

def orchestrate(workload, database, workers=2, lease_seconds=30,
                poll_seconds=0.05, idle_timeout=60, work_delay=0):
    if workers < 1:
        raise ValueError("workers must be positive")
    job, total = initialize(workload, database)
    started = time.perf_counter()
    script = str(Path(__file__).resolve())
    processes = []
    try:
        for _ in range(workers):
            processes.append(subprocess.Popen([
                sys.executable, script, "worker", "--db", str(database),
                "--job", job, "--lease-seconds", str(lease_seconds),
                "--poll-seconds", str(poll_seconds),
                "--idle-timeout", str(idle_timeout),
                "--work-delay", str(work_delay)
            ], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True))
        errors = []
        for process in processes:
            _, stderr = process.communicate(timeout=idle_timeout + lease_seconds + total * work_delay + 30)
            if process.returncode != 0:
                errors.append({"exit": process.returncode, "error": stderr[-2000:]})
        report = results(database, job)
        report.update({"elapsed_seconds": round(time.perf_counter() - started, 6),
                       "workers": workers, "job": job})
        if errors or report["completed"] != total:
            raise RuntimeError(f"worker failure: {errors}; state: {report}")
        return report
    finally:
        for process in processes:
            if process.poll() is None:
                process.kill()
                process.communicate()

def main():
    parser = argparse.ArgumentParser(description="SALT v0.4 concurrent execution")
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run")
    run.add_argument("workload")
    worker = sub.add_parser("worker")
    worker.add_argument("--job", required=True)
    for p in (run, worker):
        p.add_argument("--db", default="salt-concurrent.db")
        p.add_argument("--lease-seconds", type=float, default=30)
        p.add_argument("--poll-seconds", type=float, default=0.05)
        p.add_argument("--idle-timeout", type=float, default=60)
        p.add_argument("--work-delay", type=float, default=0)
    run.add_argument("--workers", type=int, default=2)
    worker.add_argument("--crash-after-claim", action="store_true")
    args = parser.parse_args()
    if args.command == "run":
        output = orchestrate(args.workload, args.db, args.workers,
                             args.lease_seconds, args.poll_seconds,
                             args.idle_timeout, args.work_delay)
    else:
        output = run_worker(args.db, args.job, args.lease_seconds,
                            args.poll_seconds, args.idle_timeout,
                            args.crash_after_claim, args.work_delay)
    print(json.dumps(output, indent=2))

if __name__ == "__main__":
    main()
