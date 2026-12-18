"""Measure opt-in Store overhead within the same runtime and verify a restore."""
import argparse
import hashlib
import json
from pathlib import Path
from statistics import median
import tempfile
import time

import salt
import salt_concurrent
from salt_runtime.store import Store


def benchmark(size=1000, rounds=5):
    if not 1 <= size <= 100000 or rounds < 1:
        raise ValueError("invalid size or rounds")
    items = [f"item-{i}" for i in range(size)]
    expected = [hashlib.sha256(x.encode()).hexdigest() for x in items]
    samples = []
    with tempfile.TemporaryDirectory() as root:
        path = Path(root) / "work.slt"
        path.write_text(json.dumps(dict(version=1, operation="sha256", items=items)))
        for mode, run in (("serial", salt.execute), ("concurrent", salt_concurrent.orchestrate)):
            for rep in range(rounds):
                for enabled in ((True, False) if rep % 2 else (False, True)):
                    db = path.with_name(f"{mode}-{rep}-{enabled}.db")
                    start = time.perf_counter()
                    store = Store(db) if enabled else None
                    report = run(path, db, batch_size=64)
                    elapsed = time.perf_counter() - start
                    if report["results"] != expected:
                        raise RuntimeError("unexpected output")
                    row = dict(mode=mode, store=enabled, elapsed=elapsed, db_bytes=db.stat().st_size)
                    if enabled:
                        start = time.perf_counter()
                        snapshot = store.backup(db.with_suffix(".snapshot"))
                        restored = Store(Store.restore(snapshot, db.with_suffix(".restored")))
                        row["snapshot_roundtrip"] = time.perf_counter() - start
                        after = count = 0
                        while page := restored.events(execution_id=report["execution_id"],
                                                      after=after, limit=1000, pending=True):
                            count += len(page)
                            after = page[-1]["seq"]
                        if count != size or run(path, restored.path, batch_size=64)["results"] != expected:
                            raise RuntimeError("restore verification failed")
                    samples.append(row)
    summary = []
    for mode in ("serial", "concurrent"):
        for enabled in (False, True):
            rows = [r for r in samples if r["mode"] == mode and r["store"] == enabled]
            summary.append(dict(mode=mode, store=enabled, median_s=median(r["elapsed"] for r in rows),
                                median_bytes=median(r["db_bytes"] for r in rows)))
    return dict(size=size, rounds=rounds, summary=summary, samples=samples)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--size", type=int, default=1000)
    parser.add_argument("--rounds", type=int, default=5)
    args = parser.parse_args()
    print(json.dumps(benchmark(args.size, args.rounds), indent=2))
