"""SALT: SQLite-backed, multi-process task claims and lease recovery.

Only deterministic, side-effect-free operations are supported. Claims are leases,
not a promise of exactly-once computation.
"""
import argparse
from contextlib import closing
import json
import math
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time
import threading
import uuid

from .operations import identity, resolve
from ..errors import ExecutionError, cli_error
from ..shield.validation import (MAX_ITEMS, MAX_WORKERS, OPERATIONS, duration,
                             integer, load_job, worker_limits)

from ..store.journal import full_sync
from ..store.schema import SCHEMA


class WorkerConnection(sqlite3.Connection):
    """Measure successful write transaction acquisition on this connection."""
    begins = 0
    begin_seconds = 0.0

    def execute(self, sql, parameters=()):
        if sql != "BEGIN IMMEDIATE":
            return super().execute(sql, parameters)
        start = time.perf_counter()
        cursor = super().execute(sql, parameters)
        self.begin_seconds += time.perf_counter() - start
        self.begins += 1
        return cursor


def connect(path, factory=sqlite3.Connection):
    db = sqlite3.connect(str(path), timeout=30, isolation_level=None, factory=factory)
    db.execute("PRAGMA busy_timeout=30000")
    full_sync(db)
    return db

def initialize(workload, database):
    job = load_job(workload)
    key = identity(job)
    with closing(connect(database)) as db:
        db.executescript(SCHEMA)
        db.execute("BEGIN IMMEDIATE")
        try:
            # Check existing rows under the same lock as admission. INSERT OR
            # IGNORE alone would silently reuse unrelated or incomplete state.
            saved = db.execute(
                "SELECT idx,input,operation,attempts,status,typeof(result) FROM tasks WHERE job=?",
                (key,))
            existing = 0
            for idx, item, operation, attempts, status, kind in saved:
                existing += 1
                if (type(idx) is not int or not 0 <= idx < len(job["items"])
                        or item != job["items"][idx] or operation != job["operation"]
                        or type(attempts) is not int or attempts < 0
                        or kind != ("text" if status == "done" else "null")):
                    raise ExecutionError("invalid_state", "invalid task checkpoint")
            # The primary key and validated index range prove full coverage.
            # Restarted jobs already have every task, including pending ones.
            if existing < len(job["items"]):
                db.executemany(
                    "INSERT OR IGNORE INTO tasks(job,idx,input,operation) VALUES (?,?,?,?)",
                    ((key, i, item, job["operation"]) for i, item in enumerate(job["items"]))
                )
            db.commit()
        except BaseException:
            db.rollback()
            raise
    return key, len(job["items"])

SCHEDULES = ("fifo", "balanced")


def balanced_rows(rows, size):
    """Pair large and small inputs from a bounded window of eligible tasks."""
    if len(rows) <= size:
        return rows
    ranked = sorted(rows, key=lambda row: -len(row[1].encode("utf-8")))
    heavy = (size + 1) // 2
    light = size - heavy
    # Preserve index order within each cost class, including uniform jobs.
    return ranked[:heavy] + sorted(
        ranked[heavy:], key=lambda row: len(row[1].encode("utf-8")))[:light]


def claim_batch(db, job, owner, lease_seconds, batch_size, schedule="fifo", max_task_attempts=8):
    """Claim up to batch_size tasks in one atomic write transaction."""
    if schedule not in SCHEDULES:
        raise ValueError("unknown schedule")
    duration("lease", lease_seconds)
    integer("batch", batch_size, high=MAX_ITEMS)
    integer("attempts", max_task_attempts)
    db.execute("BEGIN IMMEDIATE")
    try:
        now = time.time()
        window = batch_size
        if schedule == "balanced":
            window = min(2**63 - 1, batch_size + min(64, max(4, batch_size)))
        rows = db.execute(
            """SELECT idx,input,operation FROM tasks
               WHERE job=? AND attempts < ? AND (status='pending'
                  OR (status='claimed' AND lease_until<=?))
               ORDER BY idx LIMIT ?""", (job, max_task_attempts, now, window)
        ).fetchall()
        if schedule == "balanced":
            rows = balanced_rows(rows, batch_size)
        claimed = []
        for idx, item, operation in rows:
            if operation not in OPERATIONS:
                raise ExecutionError("invalid_state", "unsupported stored operation")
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
    duration("lease", lease_seconds)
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
        duration("lease", self.lease_seconds)
        duration("heartbeat", self.interval)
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


def claim(db, job, owner, lease_seconds, max_task_attempts=8):
    batch = claim_batch(db, job, owner, lease_seconds, 1,
                        max_task_attempts=max_task_attempts)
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

def next_batch_size(size, limit, count, seconds, lease, unsafe):
    """Reserve half the lease for jitter and use hysteresis before growing."""
    if unsafe:
        return 1
    if seconds > lease / 2:
        return max(1, size // 2)
    if count == size and seconds <= lease / 4:
        return min(limit, size * 2)
    return size


def validate_adaptive(limit, lease, delay, heartbeat):
    if type(limit) is not int or not 1 <= limit <= 2**63 - 1:
        raise ValueError("invalid adaptive batch limit")
    if not math.isfinite(lease) or not math.isfinite(delay):
        raise ValueError("adaptive timing settings must be finite")
    if heartbeat is None and delay >= lease:
        raise ValueError("single task exceeds lease without heartbeat")


def check_queue(db, job, limit):
    """A live final attempt can still commit. Only expired or pending work is exhausted."""
    now = time.time()
    bad = db.execute("""
        SELECT idx, status, attempts, lease_until FROM tasks WHERE job=? AND (
            status NOT IN ('pending','claimed','done')
            OR (status='claimed' AND (typeof(lease_until) NOT IN ('integer','real')
                OR abs(lease_until)>1e12 OR owner IS NULL OR token IS NULL))
            OR (attempts>=? AND (status='pending' OR
                (status='claimed' AND lease_until<=?))))
        LIMIT 1""", (job, limit, now)).fetchone()
    if bad:
        idx, status, attempts, expiry = bad
        if status == "pending" or (status == "claimed" and
                isinstance(expiry, (float, int)) and math.isfinite(expiry)
                and expiry <= now and attempts >= limit):
            raise ExecutionError("retry_exhausted", "retry limit exhausted",
                                 index=idx, attempts=attempts, limit=limit)
        raise ExecutionError("invalid_state", "invalid task state or lease", index=idx)


class ProgressWatch:
    """Use elapsed time for progress. Epoch time is shared only for persisted leases."""
    def __init__(self, completed, timeout):
        self.completed = completed
        self.timeout = timeout
        self.last = time.monotonic()
        self.offset = time.time() - self.last

    def check(self, completed):
        now = time.monotonic()
        if abs(time.time() - now - self.offset) > 2:
            raise ExecutionError("clock_change", "wall clock changed during execution")
        if completed > self.completed:
            self.completed = completed
            self.last = now
        elif now - self.last >= self.timeout:
            raise ExecutionError("stalled", "no committed progress", completed=completed)


def run_worker(database, job, lease_seconds=30, poll_seconds=0.05,
               idle_timeout=60, crash_after_claim=False, work_delay=0,
               batch_size=None, crash_after_compute=False,
               heartbeat_interval=None, adaptive=False, schedule="fifo",
               max_task_attempts=8):
    if batch_size is None:
        batch_size = 64 if adaptive else 1
    worker_limits(lease_seconds, poll_seconds, idle_timeout, work_delay,
                  heartbeat_interval, batch_size, max_task_attempts)
    if adaptive:
        validate_adaptive(batch_size, lease_seconds, work_delay, heartbeat_interval)
    size = 1 if adaptive else batch_size
    increases = decreases = peak = 0
    owner = uuid.uuid4().hex
    renewals = 0
    heartbeat_failures = 0
    processed = 0
    stale = 0
    claims = 0
    started = time.monotonic()
    compute_seconds = 0.0
    with closing(connect(database, WorkerConnection)) as db:
        watch = ProgressWatch(stats(db, job)["completed"],
                              idle_timeout + lease_seconds + batch_size * work_delay + 30)
        while True:
            cycle_start = time.monotonic()
            batch = claim_batch(db, job, owner, lease_seconds, size, schedule, max_task_attempts)
            if not batch:
                state = stats(db, job)
                if state["completed"] == state["total"]:
                    elapsed = time.monotonic() - started
                    return {"worker": owner, "worker_seconds": elapsed,
                            "peak_claim_size": peak, "next_batch_size": size,
                            "batch_increases": increases, "batch_decreases": decreases,
                            "compute_seconds": compute_seconds,
                            "utilization": compute_seconds / elapsed if elapsed else 0,
                            "sqlite_begin_seconds": db.begin_seconds,
                            "sqlite_begins": db.begins, "processed": processed, "stale": stale,
                            "claims": claims, "heartbeat_renewals": renewals,
                            "heartbeat_failures": heartbeat_failures, **state}
                check_queue(db, job, max_task_attempts)
                watch.check(state["completed"])
                time.sleep(min(poll_seconds, 1.0))
                continue
            watch.last = time.monotonic()
            claims += 1
            peak = max(peak, len(batch))
            renewal_failed = False
            if crash_after_claim:
                os._exit(77)
            def compute():
                nonlocal compute_seconds
                computed = []
                for idx, item, operation, token in batch:
                    task_start = time.monotonic()
                    if work_delay:
                        time.sleep(work_delay)
                    value = resolve(operation).apply(item)
                    compute_seconds += time.monotonic() - task_start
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
                    renewal_failed = True
                    heartbeat_failures += 1
            else:
                computed = compute()
                if crash_after_compute:
                    os._exit(78)
                accepted = finish_batch(db, job, owner, computed)
            if adaptive:
                updated = next_batch_size(
                    size, batch_size, len(batch), time.monotonic() - cycle_start,
                    lease_seconds, renewal_failed or accepted != len(batch))
                increases += updated > size
                decreases += updated < size
                size = updated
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

def counters(database, job):
    with closing(connect(database)) as db:
        return db.execute("""
            SELECT COUNT(CASE WHEN status='done' THEN 1 END),
                   COALESCE(SUM(attempts),0), COALESCE(SUM(MAX(attempts-1,0)),0)
            FROM tasks WHERE job=?""", (job,)).fetchone()


def telemetry(before, report, elapsed, samples, launched):
    completed, attempts, replays = before
    new = report["completed"] - completed
    claims = report["attempts"] - attempts
    repeats = report["replay_attempts"] - replays
    busy = sum(w["compute_seconds"] for w in samples)
    lifetime = sum(w["worker_seconds"] for w in samples)
    tasks = sum(w["processed"] + w["stale"] for w in samples)
    begins = sum(w["sqlite_begins"] for w in samples)
    acquisition = sum(w["sqlite_begin_seconds"] for w in samples)
    return {
        "newly_completed": new,
        "throughput_tasks_per_second": new / elapsed if elapsed else 0,
        "attempts": claims, "replay_attempts": repeats,
        "replay_rate": repeats / claims if claims else 0,
        "timed_tasks": tasks,
        "mean_task_latency_ms": 1000 * busy / tasks if tasks else None,
        "worker_utilization": busy / lifetime if lifetime else None,
        "sqlite_begins": begins,
        "mean_sqlite_begin_ms": 1000 * acquisition / begins if begins else None,
        "missing_worker_reports": launched - len(samples),
        "workers": samples,
    }


def orchestrate(workload, database, workers=2, lease_seconds=30,
                poll_seconds=0.05, idle_timeout=60, work_delay=0, batch_size=None,
                heartbeat_interval=None, max_restarts=2, max_task_attempts=8,
                inject_first_worker_crash=False, adaptive=False, max_workers=4,
                schedule="fifo", *, _cancel=None):
    """Supervise workers with bounded replacement and retry-loop detection.

    Existing API callers retain heartbeat=None; the CLI enables it by default.
    """
    if batch_size is None:
        batch_size = 64 if adaptive else 1
    if schedule not in SCHEDULES:
        raise ValueError("unknown schedule")
    if type(max_workers) is not int or not 1 <= max_workers <= MAX_WORKERS:
        raise ValueError("invalid max_workers")
    if workers != "auto":
        integer("workers", workers, high=MAX_WORKERS)
    integer("max_restarts", max_restarts, 0, 100)
    worker_limits(lease_seconds, poll_seconds, idle_timeout, work_delay,
                  heartbeat_interval, batch_size, max_task_attempts)
    if adaptive:
        validate_adaptive(batch_size, lease_seconds, work_delay, heartbeat_interval)
    elif heartbeat_interval is None and work_delay * batch_size >= lease_seconds:
        raise ValueError("expected batch delay exceeds lease without heartbeat; enable renewal or increase lease")
    job, total = initialize(workload, database)
    started = time.perf_counter()
    before = counters(database, job)
    if before[0] != total:
        with closing(connect(database)) as db:
            check_queue(db, job, max_task_attempts)
    tuning = None
    if workers == "auto":
        from ..compute.worker_tuning import calibrate
        tuning = calibrate(database, job, total - before[0], max_workers,
                           connect, orchestrate, schedule=schedule, adaptive=adaptive, batch_size=batch_size,
                           lease_seconds=lease_seconds, work_delay=work_delay,
                           heartbeat_interval=heartbeat_interval, poll_seconds=poll_seconds,
                           idle_timeout=idle_timeout, max_task_attempts=max_task_attempts)
        workers = tuning["selected"]
    # Workers need only the standard library and this exact package.
    script = str(Path(__file__).resolve().parents[1] / "__main__.py")
    command = [
        sys.executable, "-I", "-S", "-B", script, "worker", "--db", str(database),
        "--max-task-attempts", str(max_task_attempts),
        "--schedule", schedule, "--job", job, "--lease-seconds", str(lease_seconds),
        "--poll-seconds", str(poll_seconds),
        "--idle-timeout", str(idle_timeout),
        "--work-delay", str(work_delay), "--batch-size", str(batch_size)
    ]
    if heartbeat_interval is not None:
        command.extend(["--heartbeat-interval", str(heartbeat_interval)])
    if adaptive:
        command.append("--adaptive")
    processes = []
    live = set()
    reaped = set()
    restarts = 0
    failures = []
    errors = []
    watch = ProgressWatch(before[0], idle_timeout + lease_seconds
                          + min(total, batch_size) * work_delay + 30)

    samples = []

    def collect(p):
        # Worker stdout contains only a fixed-size summary, never task results.
        stdout, stderr = p.communicate()
        reaped.add(p)
        if p.returncode == 0 and stdout:
            samples.append(json.loads(stdout))
        return stderr

    def spawn():
        worker_command = list(command)
        if inject_first_worker_crash and not processes:
            worker_command.append("--crash-after-claim")
        p = subprocess.Popen(worker_command, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True)
        processes.append(p)
        live.add(p)

    try:
        for _ in range(workers if before[0] != total else 0):
            spawn()
        while True:
            if _cancel is not None and _cancel.is_set():
                raise ExecutionError("cancelled", "supervisor stopped")
            for p in list(live):
                status = p.poll()
                if status is None:
                    continue
                live.remove(p)
                stderr = collect(p)
                if status == 79:
                    with closing(connect(database)) as db:
                        check_queue(db, job, max_task_attempts)
                    raise ExecutionError("worker_state", "worker reported unsafe state")
                if status != 0:
                    failures.append({"exit": status, "error": "worker exited"})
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
                if state["completed"] == total:
                    break
                # Workers check exhaustion on empty claims. Avoid scanning all
                # pending payloads while there is still productive work.
                if not state["pending"]:
                    check_queue(db, job, max_task_attempts)
            watch.check(state["completed"])
            if not live:
                errors.append("no live workers and unfinished tasks remain")
                break
            time.sleep(min(0.05, poll_seconds))
        if errors:
            for p in live:
                if p.poll() is None:
                    p.kill()
        for p in processes:
            if p not in reaped:
                collect(p)
        if errors:
            raise ExecutionError("worker_failure", errors[0], restarts=restarts)
        report = results(database, job)
        elapsed = time.perf_counter() - started
        if tuning is not None:
            report["worker_tuning"] = tuning
        report["execution_id"] = "concurrent:" + job
        report["schedule"] = schedule
        report["telemetry"] = telemetry(before, report, elapsed, samples, len(processes))
        report.update({"elapsed_seconds": round(elapsed, 6),
                       "workers": workers, "adaptive": adaptive, "batch_size": batch_size, "job": job,
                       "worker_restarts": restarts, "worker_failures": failures,
                       "max_task_attempts": max_task_attempts,
                       "heartbeat_interval": heartbeat_interval})
        if report["completed"] != total:
            raise ExecutionError("incomplete", "unfinished tasks remain",
                                 completed=report["completed"], total=total)
        return report
    finally:
        for p in processes:
            if p.poll() is None:
                p.kill()
            if p not in reaped:
                p.communicate()

def main():
    parser = argparse.ArgumentParser(description="SALT v0.7.1.dev0 concurrent execution")
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run")
    run.add_argument("workload")
    worker = sub.add_parser("worker")
    worker.add_argument("--job", required=True)
    for p in (run, worker):
        p.add_argument("--max-task-attempts", type=int, default=8)
        p.add_argument("--db", default="salt-concurrent.db")
        p.add_argument("--lease-seconds", type=float, default=30)
        p.add_argument("--poll-seconds", type=float, default=0.05)
        p.add_argument("--idle-timeout", type=float, default=60)
        p.add_argument("--work-delay", type=float, default=0)
        p.add_argument("--schedule", choices=SCHEDULES, default="fifo")
        p.add_argument("--adaptive", action="store_true",
                       help="Adapt each worker from one item up to --batch-size")
        p.add_argument("--batch-size", type=int, default=None,
                       help="Fixed size (default 1) or adaptive ceiling (default 64)")
        p.add_argument("--heartbeat-interval", type=float, default=None)
    run.add_argument("--workers", type=lambda x: x if x == "auto" else int(x), default=2)
    run.add_argument("--max-workers", type=int, default=4, help="Auto mode ceiling")
    run.add_argument("--max-restarts", type=int, default=2)
    run.add_argument("--no-heartbeat", action="store_true")
    run.add_argument("--inject-first-worker-crash", action="store_true",
                     help="TEST ONLY: crash first worker after claiming tasks")
    worker.add_argument("--crash-after-claim", action="store_true")
    worker.add_argument("--crash-after-compute", action="store_true")
    args = parser.parse_args()
    if args.batch_size is None:
        args.batch_size = 64 if args.adaptive else 1
    if args.command == "run":
        output = orchestrate(args.workload, args.db, args.workers,
                             args.lease_seconds, args.poll_seconds,
                             args.idle_timeout, args.work_delay, args.batch_size,
                             ((args.heartbeat_interval if args.heartbeat_interval is not None
                               else args.lease_seconds / 4) if not args.no_heartbeat else None),
                             args.max_restarts, args.max_task_attempts,
                             args.inject_first_worker_crash, adaptive=args.adaptive,
                             max_workers=args.max_workers, schedule=args.schedule)
    else:
        output = run_worker(args.db, args.job, args.lease_seconds,
                            args.poll_seconds, args.idle_timeout,
                            args.crash_after_claim, args.work_delay,
                            args.batch_size, args.crash_after_compute,
                            args.heartbeat_interval, adaptive=args.adaptive, schedule=args.schedule,
                            max_task_attempts=args.max_task_attempts)
    print(json.dumps(output, indent=2))


def cli():
    try:
        main()
    except ExecutionError as error:
        print(cli_error(error), file=sys.stderr)
        sys.exit(79)
    except (ValueError, OSError, sqlite3.Error) as error:
        print(cli_error(error), file=sys.stderr)
        sys.exit(2)
