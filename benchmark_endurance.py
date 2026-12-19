"""Repeat crash recovery, delivery and restore on growing local databases."""
import argparse
import json
from pathlib import Path
import tempfile
import time

import salt_concurrent as runtime
from salt_runtime.store import Store


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def exercise(root, compact, cycle, size):
    db = root / f"live-{compact}.db"
    store = Store(db, compact=compact)
    job = root / "cycle.slt"
    items = [f"cycle-{cycle}-{i}" for i in range(size)]
    expected = [s.upper() for s in items]
    job.write_text(json.dumps(dict(version=1, operation="uppercase", items=items)))
    crash = cycle % 5 == 0
    # No second worker can drain the queue before the injected claim.
    report = runtime.orchestrate(job, db, workers=1 if crash else 2, batch_size=64, lease_seconds=2,
                                 heartbeat_interval=.5, inject_first_worker_crash=crash)
    require(report["results"] == expected, "output mismatch")
    if crash:
        require(report["worker_restarts"] and report["replay_attempts"], "missing recovery")
    events = store.events(pending=True, limit=1000)
    require(len(events) == size and {e["item_index"] for e in events} == set(range(size))
            and all(e["execution_id"] == report["execution_id"] for e in events),
            "delivery mismatch")
    require(store.acknowledge_many(e["event_id"] for e in events) == size, "ack mismatch")
    require(not store.events(pending=True), "unexpected pending events")
    if crash:
        with tempfile.TemporaryDirectory(dir=root) as folder:
            snapshot = store.backup(Path(folder) / "snapshot.db")
            copy = Store(Store.restore(snapshot, Path(folder) / "restored.db"))
            require(copy.verify() == (2 if compact else 1), "wrong schema")
            resumed = runtime.orchestrate(job, copy.path)
            require(resumed["results"] == expected and not resumed["telemetry"]["newly_completed"],
                    "snapshot resume failed")
            require(not copy.events(pending=True), "lost acknowledgments")
    return report["replay_attempts"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, default=60)
    parser.add_argument("--size", type=int, default=512)
    args = parser.parse_args()
    if args.seconds < 1 or not 128 <= args.size <= 1000:
        parser.error("positive seconds and 128 to 1000 items required")
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        start = time.monotonic()
        cycles = replays = 0
        while time.monotonic() - start < args.seconds:
            for compact in (False, True):
                replays += exercise(root, compact, cycles, args.size)
            cycles += 1
            if cycles % 10 == 0:
                print("Completed paired cycles", cycles, flush=True)
        for compact in (False, True):
            store = Store(root / f"live-{compact}.db")
            store.verify()
            cursor = count = 0
            while page := store.events(after=cursor, limit=1000):
                cursor = page[-1]["seq"]
                count += len(page)
            require(count == cycles * args.size, "event history count mismatch")
        print("::notice::Endurance " + json.dumps(dict(
            seconds=round(time.monotonic()-start, 2), paired_cycles=cycles,
            events=2*cycles*args.size, recoveries=2*((cycles+4)//5), replays=replays)))


if __name__ == "__main__":
    main()
