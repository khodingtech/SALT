"""Bounded calibration for deterministic, side-effect-free SALT jobs."""
import json
import os
from pathlib import Path
import tempfile
import time

from ..shield.validation import integer, MAX_WORKERS


def select(trials):
    best = None
    for trial in trials:
        if trial.get("excluded"):
            continue
        if best is None or trial["rate"] > best["rate"] * 1.1:
            best = trial
    return best["workers"] if best else 1


def calibrate(database, job, remaining, maximum, connect, run, **settings):
    integer("maximum", maximum, high=MAX_WORKERS)
    start = time.perf_counter()
    trials = []
    batch = 1 if settings["adaptive"] else settings["batch_size"]
    size = min(32, remaining // 4)
    if settings.get("schedule") == "balanced" and remaining <= 128:
        # Process startup dominated the short, zero-delay calibration runs.
        if not settings["work_delay"]:
            return dict(trials=[], sample_size=0, selected=1,
                        reason="short balanced job", seconds=time.perf_counter() - start)
        # Retain the full delayed sample. Short trials amplify startup noise.
        settings["poll_seconds"] = min(settings["poll_seconds"], .005)
    limit = min(maximum, os.cpu_count() or 1, size // batch)
    result = dict(trials=trials, sample_size=0, selected=1, reason="small workload or cap")
    if size >= 8 and limit >= 2 and size * settings["work_delay"] <= 1:
        from contextlib import closing
        with closing(connect(database)) as db:
            rows = db.execute("""SELECT operation,input FROM tasks
                WHERE job=? AND status!='done' ORDER BY idx LIMIT ?""",
                              (job, size)).fetchall()
        if len(rows) == size:
            result["sample_size"] = size
            with tempfile.TemporaryDirectory(dir=Path(database).resolve().parent) as folder:
                path = Path(folder) / "sample.slt"
                path.write_text(json.dumps(dict(version=1, operation=rows[0][0],
                                                items=[r[1] for r in rows]), ensure_ascii=False), encoding="utf-8")
                for count in sorted({1, 2, limit}):
                    trial = dict(workers=count)
                    trials.append(trial)
                    try:
                        report = run(path, path.with_suffix(f".{count}.db"),
                                     workers=count, max_restarts=0, **settings)
                    except (RuntimeError, ValueError):
                        trial["excluded"] = "worker failure"
                        continue
                    t = report["telemetry"]
                    busy = sum(w["sqlite_begin_seconds"] for w in t["workers"])
                    lifetime = sum(w["worker_seconds"] for w in t["workers"])
                    pressure = busy / lifetime if lifetime else 1
                    trial.update(rate=t["throughput_tasks_per_second"],
                                 sqlite_begin_fraction=pressure)
                    if t["missing_worker_reports"] or t["replay_attempts"] or any(
                            w["heartbeat_failures"] for w in t["workers"]):
                        trial["excluded"] = "unreliable sample"
                    elif count > 1 and pressure > .25:
                        trial["excluded"] = "SQLite contention"
            result.update(selected=select(trials), reason="calibration" if any(
                "excluded" not in t for t in trials) else "no reliable samples")
    elif size * settings["work_delay"] > 1:
        result["reason"] = "sample delay budget"
    result["seconds"] = time.perf_counter() - start
    return result
