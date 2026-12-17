"""Rotate fixed and adaptive settings across fresh databases."""
import json
from pathlib import Path
from statistics import median
import tempfile

from salt_concurrent import orchestrate


def benchmark():
    modes = ["fixed1", "fixed64", "adaptive"]
    runs = {mode: [] for mode in modes}
    with tempfile.TemporaryDirectory() as root:
        path = Path(root) / "job.slt"
        items = [f"task-{i}" for i in range(128)]
        path.write_text(json.dumps(dict(version=1, operation="uppercase", items=items)))
        expected = [item.upper() for item in items]
        for rep in range(3):
            for mode in modes[rep:] + modes[:rep]:
                db = Path(root) / f"{mode}-{rep}.db"
                report = orchestrate(path, db, workers=2, heartbeat_interval=7.5,
                                     adaptive=mode == "adaptive",
                                     batch_size=1 if mode == "fixed1" else 64)
                if report["results"] != expected:
                    raise RuntimeError(f"incorrect output in {mode}")
                runs[mode].append(dict(seconds=report["elapsed_seconds"],
                                       replays=report["replay_attempts"]))
    return {mode: dict(median_seconds=median(r["seconds"] for r in samples),
                       runs=samples) for mode, samples in runs.items()}


if __name__ == "__main__":
    print(json.dumps(benchmark(), indent=2))
