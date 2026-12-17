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
import threading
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

def claim_batch(db, job, owner, lease_seconds, batch_size):
    """Claim up to batch_size tasks in one atomic write transaction."""
    if batch_size < 1 or lease_seconds <= 0:
        raise ValueError("invalid batch size or lease")
    db.execute("BEGIN IMMEDIATE")
    try:
        now = time.time()
        rows = db.execute(
            """SELECT idx,input,operation FROM tasks
               WHERE job=? AND (status='pending'
                  OR (status='claimed' AND lease_until<=?))
               ORDER BY idx LIMIT ?""", (job, now, batch_size)
        ).fetchall()
        claimed = []
        for idx, item, operation in rows:
            token = uuid.uuid4().hex
            db.execute(
                """UPDATE tasks SET status='claimed',owner=?,token=?,lease_until=?,
                   attempts=attempts+1 WHERE job=? AND idx=?""",
                (owner, token, now + lease_seconds, job, idx))
            claimed.append((idx, item, operation, token))
        db.commit()
        return claimed
    except BaseException:
        db.rollback()
        raise


def renew_batch(db, job, owner, batch, lease_seconds):
    """Extend only still-owned, unexpired leases, atomically."""
    if lease_seconds <= 0:
        raise ValueError("lease_seconds must be positive")
    db.execute("BEGIN IMMEDIATE")
    try:
        now = time.time()
        renewed = 0
        for idx, _, _, token in batch:
            renewed += db.execute(
                """UPDATE tasks SET lease_until=? WHERE job=? AND idx=?
                   AND status='claimed' AND owner=? AND token=?
                   AND lease_until>?""",
                (now + lease_seconds, job, idx, owner, token, now)
            ).rowcount
        db.commit()
        return renewed
    except BaseException:
        db.rollback()
        raise


class LeaseHeartbeat:
    """Separate SQLite connection: never share the worker connection across threads."""
    def __init__(self, database, job, owner, batch, lease_seconds, interval):
        self.database = database
        self.job = job
        self.owner = owner
        self.batch = batch
        self.lease_seconds = lease_seconds
        self.interval = interval
        self.stop_event = threading.Event()
        self.thread = None
        self.renewals = 0
        self.error = None
        self.lost = False

    def __enter__(self):
        if not 0 < self.interval < self.lease_seconds:
            raise ValueError("heartbeat interval must be less than lease")
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()
        return self

    def _loop(self):
        try:
            with closing(connect(self.database)) as db:
                while not self.stop_event.wait(self.interval):
                    count = renew_batch(db, self.job, self.owner,
                                        self.batch, self.lease_seconds)
                    self.renewals += 1
                    if count != len(self.batch):
                        self.lost = True
                        break
        except Exception as exc:
            self.error = repr(exc)

    def __exit__(self, exc_type, exc, tb):
        self.stop_event.set()
        self.thread.join()
        return False


def claim(db, job, owner, lease_seconds):
    batch = claim_batch(db, job, owner, lease_seconds, 1)
    return batch[0] if batch else None


def finish_batch(db, job, owner, computed):
    """Fence and commit a batch atomically; return accepted result count."""
    db.execute("BEGIN IMMEDIATE")
    try:
        now = time.time()
        accepted = 0
        for idx, token, value in computed:
            cursor = db.execute(
                """UPDATE tasks SET status='done',result=?,owner=NULL,token=NULL,
                   lease_until=NULL WHERE job=? AND idx=? AND status='claimed'
                   AND owner=? AND token=? AND lease_until>?""",
                (value, job, idx, owner, token, now))
            accepted += cursor.rowcount
        db.commit()
        return accepted
    except BaseException:
        db.rollback()
        raise


def finish(db, job, idx, owner, token, value):
    return finish_batch(db, job, owner, [(idx, token, value)]) == 1


def stats(db, job):
    rows = dict(db.execute(
        "SELECT status,COUNT(*) FROM tasks WHERE job=? GROUP BY status", (job,)
    ))
    return {"completed": rows.get("done", 0),
            "claimed": rows.get("claimed", 0),
            "pending": rows.get("pending", 0),
            "total": sum(rows.values())}

def run_worker(database, job, lease_seconds=30, poll_seconds=0.05,
               idle_timeout=60, crash_after_claim=False, work_delay=0,
               batch_size=1, crash_after_compute=False,
               heartbeat_interval=None):
    if (lease_seconds <= 0 or poll_seconds <= 0 or idle_timeout <= 0
            or work_delay < 0 or batch_size < 1):
        raise ValueError("invalid lease, polling, timeout, delay or batch size")
    if heartbeat_interval is not None and not 0 < heartbeat_interval < lease_seconds:
        raise ValueError("heartbeat interval must be less than lease")
    owner = uuid.uuid4().hex
    renewals = 0
    heartbeat_failures = 0
    processed = 0
    stale = 0
    claims = 0
    idle_since = time.monotonic()
    with closing(connect(database)) as db:
        while True:
            batch = claim_batch(db, job, owner, lease_seconds, batch_size)
            if not batch:
                state = stats(db, job)
                if state["completed"] == state["total"]:
                    return {"worker": owner, "processed": processed, "stale": stale,
                            "claims": claims, "heartbeat_renewals": renewals,
                            "heartbeat_failures": heartbeat_failures, **state}
                if time.monotonic() - idle_since >= idle_timeout:
                    raise TimeoutError("worker idle timeout waiting for unfinished claims")
                time.sleep(poll_seconds)
                continue
            idle_since = time.monotonic()
            claims += 1
            if crash_after_claim:
                os._exit(77)
            def compute():
                computed = []
                for idx, item, operation, token in batch:
                    if work_delay:
                        time.sleep(work_delay)
                    value = (item.upper() if operation == "uppercase"
                             else hashlib.sha256(item.encode()).hexdigest())
                    computed.append((idx, token, value))
                return computed

            if heartbeat_interval is not None:
                with LeaseHeartbeat(database, job, owner, batch, lease_seconds,
                                    heartbeat_interval) as heartbeat:
                    computed = compute()
                    if crash_after_compute:
                        os._exit(78)
                    # Keep heartbeats running until the fenced commit completes.
                    accepted = finish_batch(db, job, owner, computed)
                renewals += heartbeat.renewals
                if heartbeat.error or heartbeat.lost:
                    heartbeat_failures += 1
            else:
                computed = compute()
                if crash_after_compute:
                    os._exit(78)
                accepted = finish_batch(db, job, owner, computed)
            processed += accepted
            stale += len(batch) - accepted


def results(database, job):
    with closing(connect(database)) as db:
        state = stats(db, job)
        values = db.execute(
            "SELECT idx,result,attempts FROM tasks WHERE job=? ORDER BY idx", (job,)
        ).fetchall()
        return {**state, "results": [row[1] for row in values],
                "attempts": sum(row[2] for row in values),
                "replay_attempts": sum(max(0, row[2] - 1) for row in values),
                "retried_tasks": sum(row[2] > 1 for row in values)}

def orchestrate(workload, database, workers=2, lease_seconds=30,
                poll_seconds=0.05, idle_timeout=60, work_delay=0, batch_size=1,
                heartbeat_interval=None, max_restarts=2, max_task_attempts=8,\n                inject_first_worker_crash=False):
    """Supervise workers with bounded replacement and retry-loop detection.

    Existing API callers retain heartbeat=None; the CLI enables it by default.
    """
    if (workers < 1 or batch_size < 1 or max_restarts < 0
            or max_task_attempts < 1 or lease_seconds <= 0
            or poll_seconds <= 0 or idle_timeout <= 0 or work_delay < 0):
        raise ValueError("invalid execution or recovery settings")
    if heartbeat_interval is not None and not 0 < heartbeat_interval < lease_seconds:
        raise ValueError("heartbeat interval must be less than lease")
    if heartbeat_interval is None and work_delay * batch_size >= lease_seconds:
        raise ValueError("expected batch delay exceeds lease without heartbeat; enable renewal or increase lease")
    job, total = initialize(workload, database)
    started = time.perf_counter()
    script = str(Path(__file__).resolve())
    command = [
        sys.executable, script, "worker", "--db", str(database),
        "--job", job, "--lease-seconds", str(lease_seconds),
        "--poll-seconds", str(poll_seconds),
        "--idle-timeout", str(idle_timeout),
        "--work-delay", str(work_delay), "--batch-size", str(batch_size)
    ]
    if heartbeat_interval is not None:
        command.extend(["--heartbeat-interval", str(heartbeat_interval)])
    processes = []
    live = set()
    reaped = set()
    restarts = 0
    failures = []
    errors = []
    deadline = time.monotonic() + idle_timeout + lease_seconds + total * work_delay + 30

    def spawn():
        worker_command = list(command)
        if inject_first_worker_crash and not processes:
            worker_command.append("--crash-after-claim")
        p = subprocess.Popen(worker_command, stdout=subprocess.DEVNULL,
                             stderr=subprocess.PIPE, text=True)
        processes.append(p)
        live.add(p)

    try:
        for _ in range(workers):
            spawn()
        while True:
            for p in list(live):
                status = p.poll()
                if status is None:
                    continue
                live.remove(p)
                _, stderr = p.communicate()
                reaped.add(p)
                if status != 0:
                    failures.append({"exit": status, "error": stderr[-1000:]})
                    if restarts < max_restarts:
                        restarts += 1
                        spawn()
                    else:
                        errors.append("worker restart budget exhausted")
                        break
            if errors:
                break
            with closing(connect(database)) as db:
                state = stats(db, job)
                highest = db.execute(
                    "SELECT COALESCE(MAX(attempts),0) FROM tasks WHERE job=?",
                    (job,)).fetchone()[0]
            if highest > max_task_attempts:
                errors.append(f"retry limit exceeded: task attempts={highest}, limit={max_task_attempts}")
                break
            if state["completed"] == total:
                break
            if not live:
                errors.append("no live workers and unfinished tasks remain")
                break
            if time.monotonic() >= deadline:
                errors.append("supervisor timeout")
                break
            time.sleep(min(0.05, poll_seconds))
        if errors:
            for p in live:
                if p.poll() is None:
                    p.kill()
        for p in processes:
            if p not in reaped:
                p.communicate()
                reaped.add(p)
        report = results(database, job)
        report.update({"elapsed_seconds": round(time.perf_counter() - started, 6),
                       "workers": workers, "batch_size": batch_size, "job": job,
                       "worker_restarts": restarts, "worker_failures": failures,
                       "max_task_attempts": max_task_attempts,
                       "heartbeat_interval": heartbeat_interval})
        if errors or report["completed"] != total:
            raise RuntimeError(f"worker failure: {errors}; state: {report}")
        return report
    finally:
        for p in processes:
            if p.poll() is None:
                p.kill()
                p.communicate()

def main():
    parser = argparse.ArgumentParser(description="SALT v0.4.4 concurrent execution")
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
        p.add_argument("--batch-size", type=int, default=1)
        p.add_argument("--heartbeat-interval", type=float, default=None)
    run.add_argument("--workers", type=int, default=2)
    run.add_argument("--max-restarts", type=int, default=2)
    run.add_argument("--max-task-attempts", type=int, default=8)
    run.add_argument("--no-heartbeat", action="store_true")\n    run.add_argument("--inject-first-worker-crash", action="store_true",\n                     help="TEST ONLY: crash first worker after claiming tasks")
    worker.add_argument("--crash-after-claim", action="store_true")
    worker.add_argument("--crash-after-compute", action="store_true")
    args = parser.parse_args()
    if args.command == "run":
        output = orchestrate(args.workload, args.db, args.workers,
                             args.lease_seconds, args.poll_seconds,
                             args.idle_timeout, args.work_delay, args.batch_size,
                             ((args.heartbeat_interval if args.heartbeat_interval is not None
                               else args.lease_seconds / 4) if not args.no_heartbeat else None),
                             args.max_restarts, args.max_task_attempts,\n                             args.inject_first_worker_crash)
    else:
        output = run_worker(args.db, args.job, args.lease_seconds,
                            args.poll_seconds, args.idle_timeout,
                            args.crash_after_claim, args.work_delay,
                            args.batch_size, args.crash_after_compute,
                            args.heartbeat_interval)
    print(json.dumps(output, indent=2))

if __name__ == "__main__":
    main()
