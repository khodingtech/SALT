"""Exercise installed candidate against trusted v0.9 source and back again."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from salt_runtime.sdk import Client


def check(source, root, compact):
    job = source / "examples" / "hello.slt"
    flow = source / "examples" / "hello.flow.json"
    db = root / f"state {compact}.db"

    def baseline(*args):
        return json.loads(subprocess.check_output(
            [sys.executable, str(source / "salt_sdk.py"), *args, "--db", db],
            timeout=90, cwd=root))["report"]

    # Initialize with the baseline Store implementation, outside the checkout.
    subprocess.run([sys.executable, "-I", "-c",
                    "import sys; sys.path.insert(0,sys.argv[1]); import salt_sdk; "
                    "salt_sdk.Client(sys.argv[2]).open_store(compact=sys.argv[3]=='True')",
                    str(source), db, str(compact)], cwd=root, check=True, timeout=30)
    serial = baseline("serial", job)
    concurrent = baseline("run", job, "--workers", "2")
    pipeline = baseline("flow", flow, "--parallel", "2")
    client = Client(db)
    store = client.open_store()
    assert store.verify() == (2 if compact else 1)
    before = store.events()
    assert len(before) == 12
    for _ in range(10):
        a = client.serial(job)
        b = client.run(job)
        c = client.flow(flow, parallel=2)
        assert a["results"] == b["results"] == serial["results"] == concurrent["results"]
        assert a["newly_processed"] == b["telemetry"]["newly_completed"] == 0
        assert c["outputs"] == pipeline["outputs"]
        assert all(s["newly_processed"] == 0 for s in c["steps"].values())
    assert store.events() == before
    assert store.acknowledge_many([r["event_id"] for r in before]) == 12
    fresh = root / "new.slt"
    fresh.write_text(json.dumps(dict(version=1, operation="uppercase", items=["new"])))
    assert client.run(fresh, workers=1)["results"] == ["NEW"]
    back = baseline("run", fresh)
    assert back["results"] == ["NEW"] and back["telemetry"]["newly_completed"] == 0
    assert len(store.events(pending=True)) == 1
    assert store.verify() == (2 if compact else 1)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without Python optimization")
    with tempfile.TemporaryDirectory() as temp:
        for mode in (False, True):
            check(Path(sys.argv[1]).resolve(strict=True), Path(temp), mode)
    print("::notice::Both Store schemas passed v0.9 resume, 60 repeated calls and reverse compatibility")
