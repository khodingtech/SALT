"""Exercise installed Studio from an unrelated directory without a GUI."""
import http.client
import json
from pathlib import Path
import subprocess
import sys
import sysconfig
import tempfile
import time
from urllib.parse import urlsplit


def check():
    exe = Path(sysconfig.get_path("scripts")) / ("salt-studio.exe" if sys.platform == "win32" else "salt-studio")
    examples = Path(__file__).resolve().parents[1] / "examples"
    with tempfile.TemporaryDirectory() as folder:
        # Invoke the installed entry point in-process on Windows to avoid leaving
        # a launcher child behind when the test tears down the server.
        assert exe.exists()
        subprocess.run([str(exe), "--help"], cwd=folder, check=True, timeout=10)
        command = [sys.executable, "-I", "-c", "from salt_runtime.studio import cli; cli()",
                   "--folder", str(examples)]
        with subprocess.Popen(command, cwd=folder, stdout=subprocess.PIPE, text=True) as proc:
            try:
                url = urlsplit(proc.stdout.readline().strip().split()[-1])
                assert url.hostname == "127.0.0.1" and url.fragment
                def call(path, data=None):
                    conn = http.client.HTTPConnection(url.netloc, timeout=10)
                    try:
                        if data is None:
                            conn.request("GET", path)
                        else:
                            headers = {"Authorization": "Bearer "+url.fragment,
                                       "Content-Type": "application/json", "Origin": "http://"+url.netloc}
                            conn.request("POST", path, json.dumps(data), headers)
                        response = conn.getresponse()
                        payload = response.read()
                        assert response.status in (200, 202), response.status
                        return payload if data is None else json.loads(payload)
                    finally:
                        conn.close()
                for path in ("/", "/studio.css", "/studio.js"):
                    assert len(call(path)) > 300
                for name in ("hello.slt", "hello.flow.json"):
                    for attempt in range(2):
                        call("/run", dict(name=name, workers=2, batch=64))
                        deadline = time.monotonic()+60
                        while time.monotonic() < deadline:
                            state = call("/view", {})
                            if state["status"] != "running":
                                break
                            time.sleep(.1)
                        assert state["status"] == "completed" and state["count"] == 3
                        if attempt:
                            if "steps" in state:
                                assert all(s["newly_processed"] == 0 for s in state["steps"].values())
                            else:
                                assert state["new"] == 0
                print("::notice::Installed Studio served all assets and resumed both sample runs")
            finally:
                proc.terminate()


if __name__ == "__main__":
    check()
