"""Compare FIFO and balanced claims with identical ordered SHA-256 outputs."""
import hashlib
import json
from pathlib import Path
from statistics import median
import tempfile
import time

from salt_concurrent import orchestrate


def benchmark():
    summary = {}
    with tempfile.TemporaryDirectory() as root:
        job = Path(root) / "sample.slt"
        modes = ["fifo", "balanced"]
        for case, workers, delay in [("mixed", 2, 0), ("auto", "auto", 0),
                                     ("waiting", "auto", .005)]:
            items = [str(i) * (10000 if case == "mixed" and i % 8 < 4 else 1)
                     for i in range(128)]
            expected = [hashlib.sha256(x.encode()).hexdigest() for x in items]
            job.write_text(json.dumps(dict(version=1, operation="sha256", items=items)))
            runs = {m: [] for m in modes}
            for rep in range(4):
                for mode in modes[::1 if rep % 2 == 0 else -1]:
                    db = Path(root) / f"{case}-{mode}-{rep}.db"
                    start = time.perf_counter()
                    r = orchestrate(job, db, workers=workers, max_workers=2,
                                    schedule=mode, batch_size=4, work_delay=delay,
                                    heartbeat_interval=7.5)
                    elapsed = time.perf_counter() - start
                    if r["results"] != expected:
                        raise RuntimeError("incorrect output")
                    runs[mode].append((elapsed, r.get("worker_tuning", {}).get("seconds", 0),
                                       r["replay_attempts"], r["workers"]))
            summary[case] = {
                mode: dict(wall=median(x[0] for x in rows), tuning=median(x[1] for x in rows),
                           replays=sum(x[2] for x in rows), workers=[x[3] for x in rows])
                for mode, rows in runs.items()}
    return summary


if __name__ == "__main__":
    print(json.dumps(benchmark(), indent=2))
