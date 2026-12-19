"""Bounded Store recovery exercise and paired serial write measurements."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
from statistics import median
import tempfile
import time

import salt
import salt_concurrent as runtime
from salt_runtime.store import Store


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def drain(store, delivered):
    page = store.events(pending=True, limit=1000)
    ids = {row["event_id"] for row in page}
    require(len(ids) == len(page) and ids.isdisjoint(delivered), "duplicate delivery")
    require(store.acknowledge_many(ids) == len(ids), "acknowledgment count")
    delivered.update(ids)
    return len(ids)


def audit(store, report, expected, delivered=None):
    require(report["results"] == expected, "incorrect ordered output")
    store.verify()
    cursor = 0
    ids = set()
    indices = set()
    while True:
        rows = store.events(after=cursor, limit=1000)
        if not rows:
            break
        for row in rows:
            require(row["seq"] > cursor and row["execution_id"] == report["execution_id"],
                    "event order or execution mismatch")
            cursor = row["seq"]
            require(row["event_id"] not in ids and row["item_index"] not in indices,
                    "duplicate event")
            ids.add(row["event_id"])
            indices.add(row["item_index"])
    require(indices == set(range(len(expected))), "missing or extra event")
    if delivered is not None:
        require(ids == delivered and not store.events(pending=True), "delivery mismatch")


def recover(job, expected, compact, delay):
    db = job.with_suffix(f".{int(compact)}.db")
    store = Store(db, compact=compact)
    delivered = set()
    start = time.perf_counter()
    snapshot = None
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(runtime.orchestrate, job, db, workers=4, batch_size=128,
                             lease_seconds=5, heartbeat_interval=1, work_delay=delay,
                             inject_first_worker_crash=True)
        while not future.done():
            if drain(store, delivered) and snapshot is None:
                snapshot = store.backup(db.with_suffix(".backup"))
                saved = delivered.copy()
            time.sleep(.05)
        report = future.result()
    while drain(store, delivered):
        pass
    elapsed = time.perf_counter() - start
    require(snapshot and report["worker_restarts"] >= 1 and report["replay_attempts"] > 0,
            "live snapshot or crash replay missing")
    audit(store, report, expected, delivered)
    restored = Store(Store.restore(snapshot, db.with_suffix(".copy")))
    resumed = runtime.orchestrate(job, restored.path, workers=4, batch_size=128)
    while drain(restored, saved):
        pass
    audit(restored, resumed, expected, saved)
    return dict(seconds=round(elapsed, 3), replays=report["replay_attempts"],
                delivered=len(delivered), restored=len(saved))


def writes(job, expected, rounds):
    samples = {}
    for batch in (64, 256):
        modes = ["plain", "default", "compact"]
        for rep in range(rounds):
            for mode in modes:
                db = job.with_suffix(f".{batch}-{rep}-{mode}.db")
                store = Store(db, compact=mode == "compact") if mode != "plain" else None
                start = time.perf_counter()
                result = salt.execute(job, db, batch_size=batch)
                elapsed = time.perf_counter() - start
                require(result["results"] == expected, "serial mismatch")
                if store:
                    audit(store, result, expected)
                samples.setdefault(f"{batch}/{mode}", []).append(round(elapsed, 5))
            modes = modes[1:] + modes[:1]
    return samples


def workload(path, size):
    items = [f"item-{i}" for i in range(size)]
    path.write_text(json.dumps(dict(version=1, operation="sha256", items=items)))
    return [hashlib.sha256(item.encode()).hexdigest() for item in items]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--size", type=int, default=10000)
    parser.add_argument("--delay", type=float, default=.001)
    args = parser.parse_args()
    if not (2000 <= args.size <= 100000 and 0 <= args.delay <= .1):
        parser.error("use 2000 to 100000 items and 0 to 0.1 seconds delay")
    with tempfile.TemporaryDirectory() as folder:
        job = Path(folder) / "stress.slt"
        expected = workload(job, args.size)
        summary = {}
        for compact in (False, True):
            summary["compact" if compact else "default"] = recover(job, expected, compact, args.delay)
            print(summary, flush=True)
        small = Path(folder) / "writes.slt"
        samples = writes(small, workload(small, 4096), 3)
        print(json.dumps(samples))
        summary["serial_seconds"] = {k: median(v) for k, v in samples.items()}
        print("::notice::Store stress " + json.dumps(summary))
