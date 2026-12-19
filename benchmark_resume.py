"""Alternate CLI resume trials against a trusted source checkout."""
import argparse
import json
from pathlib import Path
from statistics import median
import subprocess
import sys
import tempfile
import time


def invoke(source, job, db, engine, limit=None):
    command = [sys.executable, str(source / engine)]
    if engine == "salt_concurrent.py":
        command += ["run", "--workers", "2"]
    command += [str(job), "--db", str(db), "--batch-size", "256"]
    if limit is not None:
        command += ["--max-items", str(limit)]
    begin = time.perf_counter()
    raw = subprocess.check_output(command, cwd=job.parent, timeout=120)
    return time.perf_counter() - begin, json.loads(raw)


def compare(baseline, rounds, size):
    sources = {"baseline": baseline, "candidate": Path(__file__).resolve().parent}
    items = [f"item-{i}" for i in range(size)]
    expected = [s.upper() for s in items]
    samples = {}
    with tempfile.TemporaryDirectory() as folder:
        job = Path(folder) / "resume.slt"
        job.write_text(json.dumps(dict(version=1, operation="uppercase", items=items)))
        for case in ("serial", "partial", "concurrent"):
            engine = "salt_concurrent.py" if case == "concurrent" else "salt.py"
            limit = size//2 if case == "partial" else None
            samples[case] = {key: [] for key in sources}
            for trial in range(rounds):
                for name in list(sources)[::1 if trial % 2 == 0 else -1]:
                    with tempfile.TemporaryDirectory(dir=folder) as tmp:
                        db = Path(tmp) / "state.db"
                        _, initial = invoke(baseline, job, db, engine, limit)
                        if initial["results"] != expected[:limit]:
                            raise RuntimeError("incorrect baseline")
                        seconds, report = invoke(sources[name], job, db, engine)
                        new = (report["telemetry"]["newly_completed"] if case == "concurrent"
                               else report["newly_processed"])
                        if report["results"] != expected or new != (size-limit if limit else 0):
                            raise RuntimeError("resume mismatch")
                        samples[case][name].append(seconds)
    return samples


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--rounds", type=int, default=6)
    parser.add_argument("--size", type=int, default=10000)
    args = parser.parse_args()
    if args.rounds < 1 or not 2 <= args.size <= 100000:
        parser.error("positive rounds and 2 to 100000 items required")
    data = compare(args.baseline.resolve(strict=True), args.rounds, args.size)
    print(json.dumps(data))
    print("::notice::Resume median ms " + json.dumps({
        case: {name: round(median(times)*1000, 2) for name, times in groups.items()}
        for case, groups in data.items()}))
