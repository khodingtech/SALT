"""Compare two concurrent runners using alternating fresh database runs."""
import argparse
import json
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile


def compare(baseline, pairs=6):
    runners = {"baseline": baseline, "current": Path(__file__).with_name("salt_concurrent.py")}
    times = {name: [] for name in runners}
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "sample.slt"
        items = [f"task-{i}" for i in range(1000)]
        path.write_text(json.dumps(dict(version=1, operation="uppercase", items=items)))
        for rep in range(pairs):
            for name in (list(runners) if rep % 2 == 0 else list(reversed(runners))):
                db = Path(folder) / f"{name}-{rep}.db"
                output = subprocess.check_output([
                    sys.executable, str(runners[name]), "run", str(path),
                    "--db", str(db), "--workers", "2", "--batch-size", "16"])
                report = json.loads(output)
                if report["results"] != [item.upper() for item in items]:
                    raise RuntimeError(f"incorrect results from {name}")
                times[name].append(report["elapsed_seconds"])
    medians = {k: statistics.median(v) for k, v in times.items()}
    return {"seconds": times, "median_seconds": medians,
            "change_percent": 100 * (medians["current"] / medians["baseline"] - 1)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path, help="Path to v0.4.4 salt_concurrent.py")
    print(json.dumps(compare(parser.parse_args().baseline), indent=2))
