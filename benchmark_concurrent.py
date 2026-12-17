"""Compare SALT v0.4 one-worker and multi-worker runs on equivalent jobs."""
import argparse
import json
from pathlib import Path
import statistics
import tempfile

from salt_concurrent import orchestrate


def benchmark(size=100, repetitions=3, worker_counts=(1, 2, 4), work_delay=0):
    if size < 1 or repetitions < 1 or any(w < 1 for w in worker_counts):
        raise ValueError("size, repetitions and workers must be positive")
    report = {"version": "0.4", "size": size, "repetitions": repetitions,
              "work_delay_seconds": work_delay, "workers": {},
              "notes": ["All variants use the same SQLite claim/lease/result engine.",
                        "Per-item workload is deterministic SHA-256.",
                        "Optional work_delay simulates independent work; it is not real compute.",
                        "SQLite serializes writes; more workers may reduce throughput."]}
    with tempfile.TemporaryDirectory() as folder:
        job = Path(folder) / "bench.slt"
        job.write_text(json.dumps({"version": 1, "operation": "sha256",
                                   "items": [f"salt-bench-{i}" for i in range(size)]}),
                       encoding="utf-8")
        for workers in worker_counts:
            times = []
            for rep in range(repetitions):
                output = orchestrate(job, Path(folder) / f"w{workers}-r{rep}.db",
                                     workers=workers, work_delay=work_delay)
                assert output["completed"] == size
                assert output["attempts"] == size
                times.append(output["elapsed_seconds"])
            median = statistics.median(times)
            report["workers"][str(workers)] = {
                "median_seconds": round(median, 6),
                "items_per_second": round(size / median, 2),
                "all_seconds": times}
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--size", type=int, default=100)
    parser.add_argument("--repetitions", type=int, default=3)
    parser.add_argument("--workers", nargs="+", type=int, default=[1, 2, 4])
    parser.add_argument("--work-delay", type=float, default=0)
    parser.add_argument("--output", default="concurrency-results.json")
    args = parser.parse_args()
    output = benchmark(args.size, args.repetitions, args.workers, args.work_delay)
    Path(args.output).write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
