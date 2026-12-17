"""SALT v0.3 reproducible microbenchmark. Standard library only."""
import argparse
import hashlib
import json
import platform
import statistics
import tempfile
import time
import tracemalloc
from pathlib import Path

from salt import execute


def transform(operation, value):
    return value.upper() if operation == "uppercase" else hashlib.sha256(value.encode()).hexdigest()


def measure(action):
    tracemalloc.start()
    started = time.perf_counter()
    try:
        result = action()
    finally:
        seconds = time.perf_counter() - started
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
    return result, seconds, peak


def benchmark(size, operation, repetitions):
    items = [f"salt-item-{i:08d}" for i in range(size)]
    expected = [transform(operation, item) for item in items]
    records = {"baseline": [], "salt_fresh": [], "salt_resume": []}
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        job = root / "benchmark.slt"
        job.write_text(json.dumps({"version": 1, "operation": operation, "items": items}), encoding="utf-8")
        for run in range(repetitions):
            baseline, elapsed, peak = measure(lambda: [transform(operation, item) for item in items])
            assert baseline == expected
            records["baseline"].append((elapsed, peak))
            db = str(root / f"run-{run}.db")
            fresh, elapsed, peak = measure(lambda: execute(job, db))
            assert fresh["results"] == expected and fresh["newly_processed"] == size
            records["salt_fresh"].append((elapsed, peak))
            resumed, elapsed, peak = measure(lambda: execute(job, db))
            assert resumed["results"] == expected and resumed["newly_processed"] == 0
            records["salt_resume"].append((elapsed, peak))
    summary = {}
    for name, values in records.items():
        median_seconds = statistics.median(t for t, _ in values)
        summary[name] = {
            "median_seconds": round(median_seconds, 6),
            "tasks_per_second": round(size / median_seconds, 1) if median_seconds else None,
            "median_python_peak_kib": round(statistics.median(p for _, p in values) / 1024, 1),
        }
    summary["fresh_vs_baseline_time_ratio"] = round(
        summary["salt_fresh"]["median_seconds"] / summary["baseline"]["median_seconds"], 2
    ) if summary["baseline"]["median_seconds"] else None
    return summary


def main():
    parser = argparse.ArgumentParser(description="Benchmark SALT against plain Python")
    parser.add_argument("--sizes", nargs="+", type=int, default=[100, 1000])
    parser.add_argument("--repetitions", type=int, default=3)
    parser.add_argument("--operation", choices=["uppercase", "sha256"], default="sha256")
    parser.add_argument("--output", default=None, help="Optional JSON report path")
    args = parser.parse_args()
    if not 1 <= args.repetitions <= 20 or any(not 1 <= size <= 100000 for size in args.sizes):
        parser.error("repetitions must be 1-20; sizes must be 1-100000")
    report = {
        "benchmark_version": "0.3",
        "python": platform.python_version(),
        "platform": platform.platform(),
        "operation": args.operation,
        "repetitions": args.repetitions,
        "note": "Tracemalloc measures traced Python allocations, not total process RAM. Baseline excludes SQLite persistence.",
        "results": {str(size): benchmark(size, args.operation, args.repetitions) for size in args.sizes},
    }
    output = json.dumps(report, indent=2)
    print(output)
    if args.output:
        Path(args.output).write_text(output + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
