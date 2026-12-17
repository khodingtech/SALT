"""Compare supervised elapsed time, including all auto calibration costs."""
import json
from pathlib import Path
from statistics import median
import tempfile

from salt_concurrent import orchestrate


def benchmark():
    modes = [1, 2, "auto"]
    results = {}
    with tempfile.TemporaryDirectory() as folder:
        job = Path(folder) / "job.slt"
        items = [f"task-{i}" for i in range(128)]
        job.write_text(json.dumps(dict(version=1, operation="uppercase", items=items)))
        for delay in (0, .005):
            runs = {str(m): [] for m in modes}
            for i in range(3):
                for mode in modes[i:] + modes[:i]:
                    db = job.with_name(f"{delay}-{i}-{mode}.db")
                    report = orchestrate(job, db, workers=mode, max_workers=2,
                                         work_delay=delay, batch_size=4, heartbeat_interval=7.5)
                    if report["results"] != [x.upper() for x in items]:
                        raise RuntimeError("unexpected results")
                    runs[str(mode)].append(dict(seconds=report["elapsed_seconds"],
                                                selected=report["workers"],
                                                replays=report["replay_attempts"],
                                                tuning=report.get("worker_tuning", {}).get("seconds", 0)))
            results[str(delay)] = {
                mode: dict(median_seconds=median(r["seconds"] for r in rows),
                           median_tuning=median(r["tuning"] for r in rows),
                           selected=[r["selected"] for r in rows],
                           replays=sum(r["replays"] for r in rows))
                for mode, rows in runs.items()}
    return results


if __name__ == "__main__":
    print(json.dumps(benchmark(), indent=2))
