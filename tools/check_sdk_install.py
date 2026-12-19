"""Run with the installed wheel's isolated Python."""
import json
from pathlib import Path
import subprocess
import sys
import sysconfig
import tempfile

from salt_runtime.sdk import API_VERSION, Client, validate


ROOT = Path(__file__).resolve().parents[1]
BIN = Path(sysconfig.get_path("scripts"))
JOB = ROOT / "examples" / "hello.slt"
FLOW = ROOT / "examples" / "hello.flow.json"


def command(name, *args):
    tool = BIN / (name + (".exe" if sys.platform == "win32" else ""))
    return json.loads(subprocess.check_output([str(tool), *args], cwd=folder, timeout=60))


with tempfile.TemporaryDirectory() as folder:
    db = Path(folder) / "sdk test.db"
    client = Client(db)
    assert command("salt-sdk", "validate", JOB)["report"] == validate(JOB)
    assert not db.exists()
    first = command("salt-serial", JOB, "--db", db)
    second = command("salt-sdk", "serial", JOB, "--db", db)
    assert API_VERSION == second["api_version"] == 1
    assert second["report"]["newly_processed"] == 0
    assert second["report"]["results"] == first["results"]
    report = command("salt-sdk", "run", JOB, "--workers", "auto", "--adaptive", "--db", db)
    assert report["report"]["results"] == first["results"]
    assert client.run(JOB)["telemetry"]["newly_completed"] == 0
    flow = command("salt-sdk", "flow", FLOW, "--parallel", "2", "--db", db)
    assert client.flow(FLOW)["outputs"] == flow["report"]["outputs"]
    for name in ("sdk_labels.py", "sdk_receipts.py"):
        subprocess.run([sys.executable, "-I", str(ROOT / "examples" / name)],
                       cwd=folder, timeout=60, check=True)
    print("::notice::SDK v1 wheel passed CLI, resume, Flow and both applications")
