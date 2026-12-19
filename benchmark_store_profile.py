"""Rotate fresh databases in separate interpreters. Only use trusted checkouts."""
import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
from statistics import median
import subprocess
import sys
import tempfile
from time import perf_counter


def sample(source, job, db, engine, profile):
    sys.path.insert(0, str(source))
    import salt
    import salt_concurrent
    from salt_runtime.store import Store
    run = salt.execute if engine == "serial" else salt_concurrent.orchestrate
    expected = [hashlib.sha256(s.encode()).hexdigest()
                for s in json.loads(job.read_text(encoding="utf-8"))["items"]]
    start = perf_counter()
    store = None
    if profile == "compact":
        store = Store(db, compact=True)
    elif profile != "plain":
        store = Store(db)
    if profile == "wal":
        store.configure_journal("wal")
    ready = perf_counter()
    result = run(job, db, batch_size=64)
    end = perf_counter()
    if result["results"] != expected or result.get("replay_attempts", 0):
        raise RuntimeError("wrong output or unexpected replay")
    row = dict(setup_ms=(ready-start)*1000, execution_ms=(end-ready)*1000,
               total_ms=(end-start)*1000, db_bytes=db.stat().st_size)
    if store:
        with closing(sqlite3.connect(db)) as conn:
            try:
                row["pages_bytes"] = dict(conn.execute(
                    "SELECT name,SUM(pgsize) FROM dbstat GROUP BY name"))
            except sqlite3.OperationalError:  # optional SQLite extension
                row["pages_bytes"] = None
        events = store.events(pending=True, limit=1000)
        if len(events) != len(expected):
            raise RuntimeError("incomplete event history")
        ids = [e["event_id"] for e in events[:32]]
        start = perf_counter()
        if not hasattr(store, "acknowledge_many"):
            changed = sum(store.acknowledge(i) for i in ids)
        else:
            changed = store.acknowledge_many(ids)
        row["ack32_ms"] = (perf_counter()-start)*1000
        if changed != 32 or len(store.events(pending=True, limit=1000)) != len(events)-32:
            raise RuntimeError("delivery count mismatch")
        snapshot = store.backup(db.with_suffix(".snapshot"))
        restored = Store(Store.restore(snapshot, db.with_suffix(".restored")))
        if store.events(limit=1000) != restored.events(limit=1000):
            raise RuntimeError("restored events differ")
        if run(job, restored.path, batch_size=64)["results"] != expected:
            raise RuntimeError("restored results differ")
    return row


def compare(baseline, rounds):
    if rounds < 1:
        raise ValueError("positive rounds required")
    source = Path(__file__).resolve().parent
    profiles = ["plain", "baseline", "default", "compact"]
    if sqlite3.sqlite_version_info >= (3, 51, 3):
        profiles.append("wal")
    samples = {}
    with tempfile.TemporaryDirectory() as folder:
        job = Path(folder) / "profile.slt"
        job.write_text(json.dumps(dict(version=1, operation="sha256",
                                       items=[f"item-{i}" for i in range(1000)])))
        for engine in ("serial", "concurrent"):
            for rep in range(rounds):
                offset = rep % len(profiles)
                for profile in profiles[offset:] + profiles[:offset]:
                    root = baseline if profile == "baseline" else source
                    db = job.with_name(f"{engine}-{profile}-{rep}.db")
                    cmd = [sys.executable, "-I", str(source / "benchmark_store_profile.py"),
                           "--sample", str(root), str(job), str(db), engine, profile]
                    result = json.loads(subprocess.check_output(cmd, cwd=folder, timeout=90))
                    samples.setdefault(engine + "/" + profile, []).append(result)
    summary = {key: {metric: round(median(r[metric] for r in rows), 3)
                     for metric in rows[0] if metric != "pages_bytes"}
               for key, rows in samples.items()}
    return dict(sqlite=sqlite3.sqlite_version, rounds=rounds, summary=summary, samples=samples)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--baseline", type=Path, help="Trusted v0.7.1 checkout directory")
    mode.add_argument("--sample", nargs=5, help=argparse.SUPPRESS)
    parser.add_argument("--rounds", type=int, default=5)
    args = parser.parse_args()
    if args.sample:
        source, job, db, engine, profile = args.sample
        print(json.dumps(sample(source, Path(job), Path(db), engine, profile)))
    else:
        print(json.dumps(compare(args.baseline.resolve(strict=True), args.rounds), indent=2))
