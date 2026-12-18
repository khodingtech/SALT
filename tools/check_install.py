"""Exercise an installed wheel outside the source tree. Use a fresh venv."""
import json
from pathlib import Path
import subprocess
import sys
import sysconfig
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def check():
    with tempfile.TemporaryDirectory() as directory:
        def run(*args):
            return json.loads(subprocess.check_output(args, cwd=directory, timeout=60))

        scripts = Path(sysconfig.get_path("scripts"))
        suffix = ".exe" if sys.platform == "win32" else ""
        serial = str(scripts / ("salt-serial" + suffix))
        concurrent = str(scripts / ("salt-runtime" + suffix))
        path = str(ROOT / "examples" / "hello.slt")
        expected = ["ACORNHOEK", "KHODING TECHNOLOGIES", "SALT"]
        first = run(serial, path, "--db", "serial.db", "--max-items", "1")
        if first["completed"] != 1:
            raise RuntimeError("serial checkpoint failed")
        result = run(sys.executable, "-I", "-c",
                     "import json,sys,salt_runtime as s; "
                     "print(json.dumps(s.execute(sys.argv[1], 'serial.db')))", path)
        if result["newly_processed"] != 2 or result["results"] != expected:
            raise RuntimeError("installed API resume failed")

        result = run(concurrent, "run", path, "--workers", "1", "--adaptive",
                     "--schedule", "balanced", "--db", "concurrent.db",
                     "--lease-seconds", "1", "--inject-first-worker-crash")
        if result["worker_restarts"] != 1 or result["results"] != expected:
            raise RuntimeError("installed worker replacement failed")
        result = run(sys.executable, "-I", "-m", "salt_runtime", "run", path,
                     "--workers", "auto", "--db", "concurrent.db")
        if result["telemetry"]["attempts"] or result["results"] != expected:
            raise RuntimeError("installed module resume failed")
        print("Installed API, both entry points, worker recovery and module resume passed")


if __name__ == "__main__":
    check()
