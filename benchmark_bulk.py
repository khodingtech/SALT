"""v0.4.1 concurrency benchmark: worker and batch-size matrix."""
import argparse
import json
from pathlib import Path
import statistics
import tempfile

from salt_concurrent import orchestrate


def benchmark(size=200, repetitions=5, workers=(1, 2, 4),
              batch_sizes=(1, 5, 10, 25, 50), work_delay=0):
    if (size < 1 or repetitions < 1 or work_delay < 0
            or any(w < 1 for w in workers) or any(b < 1 for b in batch_sizes)):
        raise ValueError("invalid benchmark settings")
    report = {
        "version": "0.4.1", "size": size, "repetitions": repetitions,
        "work_delay_seconds": work_delay,
        "notes": [
            "Each run uses a fresh SQLite database and identical SHA-256 inputs.",
            "Elapsed time includes process startup and task coordination, but not initial database population.",
            "Optional delay simulates independent work, not CPU-bound computation.",
            "Median and range describe observed variability, not statistical significance.",
            "Bulk claims use a fixed lease; a batch exceeding its lease may be recomputed."
        ],
        "results": {}
    }
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "bench.slt"
        path.write_text(json.dumps({"version": 1, "operation": "sha256",
                                    "items": [f"item-{i}" for i in range(size)]}),
                        encoding="utf-8")
        for batch in batch_sizes:
            for worker_count in workers:
                elapsed = []
                attempts = []
                for repeat in range(repetitions):
                    db = Path(folder) / f"b{batch}-w{worker_count}-r{repeat}.db"
                    result = orchestrate(path, db, workers=worker_count,
                                         batch_size=batch, work_delay=work_delay,
                                         lease_seconds=max(30, size * work_delay + 5))
                    if result["completed"] != size or any(v is None for v in result["results"]):
                        raise AssertionError("incomplete workload")
                    elapsed.append(result["elapsed_seconds"])
                    attempts.append(result["attempts"])
                median = statistics.median(elapsed)
                report["results"][f"batch={batch},workers={worker_count}"] = {
                    "batch_size": batch, "workers": worker_count,
                    "median_seconds": round(median, 6),
                    "items_per_second": round(size / median, 2),
                    "min_seconds": min(elapsed), "max_seconds": max(elapsed),
                    "attempts": attempts, "all_seconds": elapsed}
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--size", type=int, default=200)
    parser.add_argument("--repetitions", type=int, default=5)
    parser.add_argument("--workers", nargs="+", type=int, default=[1, 2, 4])
    parser.add_argument("--batch-sizes", nargs="+", type=int, default=[1, 5, 10, 25, 50])
    parser.add_argument("--work-delay", type=float, default=0)
    parser.add_argument("--output", default="bulk-results.json")
    args = parser.parse_args()
    report = benchmark(args.size, args.repetitions, args.workers,
                       args.batch_sizes, args.work_delay)
    Path(args.output).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
