"""Compare the same CLI workload against a trusted local baseline checkout."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time

try:
    import psutil  # Optional external observer. The runtime never imports it.
except ImportError:
    psutil = None


def observe(process, cpu):
    rss = 0
    try:
        parent = psutil.Process(process.pid)
        for p in [parent, *parent.children(recursive=True)]:
            with p.oneshot():
                rss += p.memory_info().rss
                times = p.cpu_times()
                cpu[p.pid] = times.user + times.system
    except psutil.Error:
        pass
    return rss


def measure(script, path, db, expected, case, batch_size):
    workers = {"crash": "1", "adaptive": "auto"}.get(case, "2")
    command = [sys.executable, str(script), "run", str(path), "--db", str(db),
               "--workers", workers, "--batch-size", str(batch_size)]
    if case == "crash":
        command += ["--inject-first-worker-crash",
                    "--lease-seconds", "1", "--poll-seconds", ".02"]
    if case == "adaptive":
        command += ["--adaptive", "--schedule", "balanced"]
    cpu = {}
    peak = 0
    with tempfile.TemporaryFile() as output:
        start = time.perf_counter()
        with subprocess.Popen(command, stdout=output, stderr=output) as process:
            while process.poll() is None:
                if psutil:
                    peak = max(peak, observe(process, cpu))
                time.sleep(.01)
            elapsed = time.perf_counter() - start
            if process.returncode:
                return dict(error="runner failed", exit=process.returncode, wall_s=elapsed)
        output.seek(0)
        report = json.load(output)
    t = report["telemetry"]
    return dict(wall_s=elapsed, tasks_s=len(expected)/elapsed, db_bytes=db.stat().st_size,
                correct=report["results"] == expected, replays=report["replay_attempts"],
                replay_rate=t["replay_rate"], retry_fraction=report["retried_tasks"]/len(expected),
                restarts=report["worker_restarts"], sqlite_ms=t["mean_sqlite_begin_ms"],
                peak_tree_mib=peak/2**20 if peak else None,
                cpu_core_percent=100*sum(cpu.values())/elapsed if cpu else None)


def benchmark(baseline, rounds=5, size=128, cases=("fixed", "adaptive", "crash"), batch_size=16):
    runners = {"current": Path(__file__).with_name("salt_concurrent.py")}
    if baseline is not None:
        runners["baseline"] = Path(baseline)
    result = dict(platform=platform.platform(), python=platform.python_version(),
                  sqlite=sqlite3.sqlite_version, observer=psutil.__version__ if psutil else None,
                  cpus=os.cpu_count(), rounds=rounds, size=size, batch_size=batch_size, cases={})
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "sample.slt"
        for case in cases:
            count = min(32, size) if case == "crash" else size
            items = [f"item-{i}" for i in range(count)]
            if case == "large":
                items = ["x" * 96000 + str(i) for i in range(128)]
            expected = [hashlib.sha256(x.encode()).hexdigest() for x in items]
            path.write_text(json.dumps(dict(version=1, operation="sha256", items=items)),
                            encoding="utf-8")
            runs = {name: [] for name in runners}
            for rep in range(rounds):
                for name in list(runners)[::1 if rep % 2 == 0 else -1]:
                    db = path.with_name(f"{case}-{name}-{rep}.db")
                    try:
                        sample = measure(runners[name], path, db, expected, case, batch_size)
                    except (ValueError, KeyError, OSError) as exc:
                        sample = dict(error=type(exc).__name__)
                    runs[name].append(sample)
            result["cases"][case] = {}
            for name, rows in runs.items():
                valid = [r for r in rows if r.get("correct") and
                         (case != "crash" or (r["restarts"] == 1 and r["replays"] > 0))]
                times = [r["wall_s"] for r in valid]
                result["cases"][case][name] = dict(
                    failures=len(rows)-len(valid), samples=rows,
                    median_s=statistics.median(times) if times else None,
                    range_s=[min(times), max(times)] if times else None)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, help="Trusted v0.5.4 salt_concurrent.py")
    parser.add_argument("--rounds", type=int, default=5)
    parser.add_argument("--size", type=int, default=128)
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--cases", nargs="+", choices=("fixed", "adaptive", "crash", "large"),
                        default=["fixed", "adaptive", "crash"])
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.rounds < 1 or not 1 <= args.size <= 100000 or not 1 <= args.batch_size <= 100000:
        parser.error("invalid rounds or size")
    data = benchmark(args.baseline, args.rounds, args.size, args.cases, args.batch_size)
    payload = json.dumps(data, indent=2)
    if args.output:
        args.output.write_text(payload, encoding="utf-8")
    else:
        print(payload)
    sys.exit(int(any(m["failures"] for c in data["cases"].values() for m in c.values())))
