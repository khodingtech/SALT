"""SALT v0.3.1 SQLite durability comparison; no third-party dependencies."""
import argparse
import hashlib
import json
import platform
import sqlite3
import statistics
import tempfile
import time
import tracemalloc
from contextlib import closing
from pathlib import Path

from salt import execute


def transform(operation, value):
    return value.upper() if operation == "uppercase" else hashlib.sha256(value.encode()).hexdigest()


def measure(action):
    tracemalloc.start()
    start = time.perf_counter()
    try:
        result = action()
    finally:
        elapsed = time.perf_counter() - start
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
    return result, elapsed, peak


def durable_baseline(items, operation, database, batch_size=1):
    """Independent SQLite baseline with same schema, transaction batch interval and sync defaults."""
    with closing(sqlite3.connect(database)) as db:
        db.execute("CREATE TABLE results (job TEXT, idx INTEGER, result TEXT, PRIMARY KEY(job, idx))")
        pending = []
        for idx, item in enumerate(items):
            pending.append(("baseline", idx, transform(operation, item)))
            if len(pending) >= batch_size:
                db.executemany("INSERT INTO results VALUES (?, ?, ?)", pending)
                db.commit()
                pending.clear()
        if pending:
            db.executemany("INSERT INTO results VALUES (?, ?, ?)", pending)
            db.commit()
        return [row[0] for row in db.execute("SELECT result FROM results ORDER BY idx")]


def benchmark_batches(size, operation, repetitions, batch_sizes=(1, 10, 50, 100)):
    if size < 1 or repetitions < 1 or not batch_sizes or any(batch < 1 for batch in batch_sizes):
        raise ValueError("size, repetitions and batch sizes must be positive")
    items = [f"salt-item-{idx:08d}" for idx in range(size)]
    expected = [transform(operation, item) for item in items]
    records = {}
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        job = root / "benchmark.slt"
        job.write_text(json.dumps({"version": 1, "operation": operation, "items": items}), encoding="utf-8")
        for batch in batch_sizes:
            records[str(batch)] = {"durable_baseline": [], "salt_fresh": [], "salt_resume": []}
            for repeat in range(repetitions):
                baseline_db = root / f"baseline-{batch}-{repeat}.db"
                result, elapsed, peak = measure(lambda: durable_baseline(items, operation, baseline_db, batch))
                if result != expected:
                    raise AssertionError("Baseline produced incorrect results")
                records[str(batch)]["durable_baseline"].append((elapsed, peak))
                salt_db = root / f"salt-{batch}-{repeat}.db"
                result, elapsed, peak = measure(lambda: execute(job, salt_db, batch_size=batch))
                if result["results"] != expected or result["newly_processed"] != size:
                    raise AssertionError("SALT produced incorrect fresh results")
                records[str(batch)]["salt_fresh"].append((elapsed, peak))
                result, elapsed, peak = measure(lambda: execute(job, salt_db, batch_size=batch))
                if result["results"] != expected or result["newly_processed"] != 0:
                    raise AssertionError("SALT produced incorrect resume results")
                records[str(batch)]["salt_resume"].append((elapsed, peak))
    summary = {}
    for batch, modes in records.items():
        summary[batch] = {}
        for mode, samples in modes.items():
            median = statistics.median(t for t, _ in samples)
            summary[batch][mode] = {
                "median_seconds": round(median, 6),
                "items_per_second": round(size / median, 1) if median else None,
                "median_python_peak_kib": round(statistics.median(p for _, p in samples) / 1024, 1),
            }
        baseline_time = summary[batch]["durable_baseline"]["median_seconds"]
        summary[batch]["salt_to_durable_baseline_ratio"] = (
            round(summary[batch]["salt_fresh"]["median_seconds"] / baseline_time, 2)
            if baseline_time else None
        )
    return summary


def main():
    parser = argparse.ArgumentParser(description="SALT checkpoint batch benchmarks")
    parser.add_argument("--size", type=int, default=1000)
    parser.add_argument("--repetitions", type=int, default=3)
    parser.add_argument("--batch-sizes", nargs="+", type=int, default=[1, 10, 50, 100])
    parser.add_argument("--operation", choices=["uppercase", "sha256"], default="sha256")
    parser.add_argument("--output", default=None)
    args = parser.parse_args()
    if not 1 <= args.size <= 100000 or not 1 <= args.repetitions <= 20 or any(not 1 <= b <= 100000 for b in args.batch_sizes):
        parser.error("size must be 1-100000, repetitions 1-20, batch sizes 1-100000")
    report = {
        "version": "0.3.1", "python": platform.python_version(),
        "platform": platform.platform(), "size": args.size, "operation": args.operation,
        "repetitions": args.repetitions,
        "notes": [
            "Both durable modes use SQLite default journal and synchronous settings and commit every N items.",
            "Baseline does not implement SALT's fingerprinting, resumption or task validation.",
            "Resume throughput means items checked, not new transforms.",
            "tracemalloc excludes native SQLite allocations and is not total RAM.",
        ],
        "batches": benchmark_batches(args.size, args.operation, args.repetitions, args.batch_sizes),
    }
    output = json.dumps(report, indent=2)
    print(output)
    if args.output:
        Path(args.output).write_text(output + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
