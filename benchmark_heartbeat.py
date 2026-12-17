"""SALT v0.4.3: heartbeat A/B performance and replay diagnostics.

Use independent fresh SQLite databases for every repetition. No claims of
statistical significance are made from the small default sample.
"""
import argparse
import json
from pathlib import Path
import statistics
import tempfile

from salt_concurrent import orchestrate


def benchmark(size=24, repetitions=5, workers=2, batch_size=6,
              lease_seconds=0.35, work_delay=0.04,
              heartbeat_interval=0.08, poll_seconds=0.02):
    if (size < 1 or repetitions < 1 or workers < 1 or batch_size < 1
            or lease_seconds <= 0 or work_delay < 0 or poll_seconds <= 0
            or not 0 < heartbeat_interval < lease_seconds):
        raise ValueError("invalid benchmark parameters")
    report = {
        "version": "0.4.3", "size": size, "repetitions": repetitions,
        "workers": workers, "batch_size": batch_size,
        "lease_seconds": lease_seconds, "work_delay_seconds": work_delay,
        "heartbeat_interval_seconds": heartbeat_interval,
        "modes": {}, "notes": [
            "A/B tests use identical deterministic items, but fresh SQLite databases.",
            "Default batch duration is shorter than the lease; deliberately longer delays can cause no-heartbeat failures.",
            "Results are median and observed range, not statistical confidence intervals.",
            "work_delay is a simulated wait, not CPU-bound processing.",
            "A short lease with a busy or suspended process can still expire despite heartbeat."
        ]
    }
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "comparison.slt"
        path.write_text(json.dumps({
            "version": 1, "operation": "sha256",
            "items": [f"item-{i}" for i in range(size)]
        }), encoding="utf-8")
        for mode, interval in (("off", None), ("on", heartbeat_interval)):
            runs = []
            for rep in range(repetitions):
                db = Path(folder) / f"{mode}-{rep}.db"
                try:
                    result = orchestrate(
                        path, db, workers=workers, batch_size=batch_size,
                        lease_seconds=lease_seconds, heartbeat_interval=interval,
                        work_delay=work_delay, poll_seconds=poll_seconds,
                        idle_timeout=max(10, size * work_delay * 4))
                    runs.append({
                        "elapsed_seconds": result["elapsed_seconds"],
                        "attempts": result["attempts"],
                        "replay_attempts": result["replay_attempts"],
                        "retried_tasks": result["retried_tasks"],
                        "completed": result["completed"], "error": None
                    })
                except Exception as exc:
                    runs.append({"error": str(exc)[:1000]})
            successful = [r for r in runs if r["error"] is None]
            elapsed = [r["elapsed_seconds"] for r in successful]
            report["modes"][mode] = {
                "successful_runs": len(successful),
                "failed_runs": repetitions - len(successful),
                "median_seconds": round(statistics.median(elapsed), 6) if elapsed else None,
                "min_seconds": min(elapsed) if elapsed else None,
                "max_seconds": max(elapsed) if elapsed else None,
                "median_replay_attempts": statistics.median(
                    [r["replay_attempts"] for r in successful]) if successful else None,
                "runs": runs
            }
    return report


def main():
    p = argparse.ArgumentParser(description="SALT v0.4.3 heartbeat A/B benchmark")
    p.add_argument("--size", type=int, default=24)
    p.add_argument("--repetitions", type=int, default=5)
    p.add_argument("--workers", type=int, default=2)
    p.add_argument("--batch-size", type=int, default=6)
    p.add_argument("--lease-seconds", type=float, default=0.35)
    p.add_argument("--work-delay", type=float, default=0.04)
    p.add_argument("--heartbeat-interval", type=float, default=0.08)
    p.add_argument("--poll-seconds", type=float, default=0.02)
    p.add_argument("--output", default="heartbeat-comparison.json")
    args = p.parse_args()
    report = benchmark(args.size, args.repetitions, args.workers,
                       args.batch_size, args.lease_seconds, args.work_delay,
                       args.heartbeat_interval, args.poll_seconds)
    Path(args.output).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
