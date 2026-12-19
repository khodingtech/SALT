"""RC2-only diagnostic harness. No runtime modifications."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import platform
import sqlite3
import tempfile
import time
from unittest.mock import patch

from benchmark_endurance import exercise, require, runtime, Store


def notice(label, data):
    print("::notice::" + label + " " + json.dumps(data, separators=(",", ":")), flush=True)


def blocked_writer(root, lease):
    """Hold the sole writer slot through several heartbeat deadlines."""
    path = root / f"blocked-{lease}.db"
    store = Store(path)
    job = root / "blocked.slt"
    items = [str(i) for i in range(64)]
    job.write_text(json.dumps(dict(version=1, operation="uppercase", items=items)))
    key, _ = runtime.initialize(job, path)
    with closing(runtime.connect(path)) as worker, closing(runtime.connect(path)) as blocker:
        batch = runtime.claim_batch(worker, key, "worker", lease, 64)
        require(len(batch) == 64, "short claim")
        computed = [(idx, token, item.upper()) for idx, item, _, token in batch]
        blocker.execute("BEGIN IMMEDIATE")
        with runtime.LeaseHeartbeat(path, key, "worker", batch, lease, .5) as hb:
            time.sleep(2.4)
            blocker.rollback()
            hb.thread.join(.25)
            accepted = runtime.finish_batch(worker, key, "worker", computed)
        require(not hb.error, "heartbeat error")
    result = runtime.orchestrate(job, path, workers=1, batch_size=64)
    rows = store.events()
    notice("writer probe", dict(lease=lease, lost=hb.lost, accepted=accepted,
                                replay=result["replay_attempts"], events=len(rows)))
    require(result["results"] == items and len(rows) == 64 and
            {e["item_index"] for e in rows} == set(range(64)), "incorrect recovery")
    require(accepted == (0 if lease == 2 else 64) and
            result["replay_attempts"] == 64 - accepted, "unexpected lease outcome")
    store.verify()


def observe(root, cycles, control):
    original = runtime.orchestrate
    records = []

    def traced(job, db, **kwargs):
        if control and "inject_first_worker_crash" in kwargs:
            kwargs.update(lease_seconds=30, heartbeat_interval=7.5)
        report = original(job, db, **kwargs)
        if "inject_first_worker_crash" not in kwargs:
            return report
        telemetry = report["telemetry"]
        workers = telemetry["workers"]
        expected = 64 if kwargs["inject_first_worker_crash"] else 0
        with closing(sqlite3.connect(db)) as conn:
            histogram = dict(conn.execute(
                "SELECT attempts,count(*) FROM tasks WHERE job=? GROUP BY attempts",
                (report["job"],)))
        row = dict(cycle=cycle, compact=compact, expected=expected,
                   replay=report["replay_attempts"], retries=histogram,
                   exits=[f["exit"] for f in report["worker_failures"]],
                   missing=telemetry["missing_worker_reports"],
                   stale=sum(w["stale"] for w in workers),
                   heartbeat_failures=sum(w["heartbeat_failures"] for w in workers),
                   begin_ms=telemetry["mean_sqlite_begin_ms"])
        records.append(row)
        print(json.dumps(row), flush=True)
        if row["replay"] != expected or row["exits"] != ([77] if expected else []):
            notice("unexpected cycle", row)
        require(sum((n-1)*count for n, count in histogram.items()) == row["replay"],
                "telemetry mismatch")
        return report

    with patch.object(runtime, "orchestrate", traced):
        for cycle in range(cycles):
            if control and cycle % 5 == 0:
                continue
            for compact in (False, True):
                exercise(root, compact, cycle, 1000)
    pairs = cycles - (cycles+4)//5 if control else cycles
    require(pairs > 0 and len(records) == pairs*2, "missing report")
    for compact in (False, True):
        store = Store(root / f"live-{compact}.db")
        store.verify()
        require(not store.events(pending=True), "pending deliveries")
    notice("default lease control" if control else "unforced timing", dict(jobs=len(records), events=len(records)*1000,
           expected=sum(r["expected"] for r in records),
           replay=sum(r["replay"] for r in records), stale=sum(r["stale"] for r in records),
           heartbeat_failures=sum(r["heartbeat_failures"] for r in records),
           exits=sum(len(r["exits"]) for r in records)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cycles", type=int, default=20)
    parser.add_argument("--control", action="store_true",
                        help="Only run non-crash cycles with default CLI lease and heartbeat")
    args = parser.parse_args()
    if not 1 <= args.cycles <= 1000:
        parser.error("choose 1 to 1000 cycles")
    notice("environment", [platform.python_version(), sqlite3.sqlite_version])
    with tempfile.TemporaryDirectory() as tmp:
        for seconds in (() if args.control else (2, 5)):
            blocked_writer(Path(tmp), seconds)
        observe(Path(tmp), args.cycles, args.control)
