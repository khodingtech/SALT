"""Exercise installed Studio from an unrelated directory without a GUI."""
import http.client
import os
import json
from pathlib import Path
import shutil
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
        for name in ("hello.slt", "hello.flow.json"):
            shutil.copyfile(examples / name, Path(folder) / name)
        # Invoke the installed entry point in-process on Windows to avoid leaving
        # a launcher child behind when the test tears down the server.
        assert exe.exists()
        subprocess.run([str(exe), "--help"], cwd=folder, check=True, timeout=10)
        command = [sys.executable, "-I", "-c", "from salt_runtime.studio import cli; cli()",
                   "--folder", folder]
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
                        assert response.status in (200, 201, 202), response.status
                        return payload if data is None else json.loads(payload)
                    finally:
                        conn.close()
                answer = call("/ask", {"question": "What is SALT?"})
                assert answer["topic"] == "purpose" and "README.md" in answer["source"]
                for path in ("/", "/studio.css", "/studio.js", "/builder", "/builder.css", "/builder.js"):
                    assert len(call(path)) > 300
                builder = call("/pipeline", {"action":"config"})
                for kind in ("business", "machine"):
                    sample = builder["templates"][kind]
                    result = call("/pipeline", dict(action="test", **sample))
                    assert result["ok"] and result["steps"][0]["preview"]
                call("/automate", dict(action="create", name="office", seconds=60,
                                       **builder["templates"]["business"]))
                deadline = time.monotonic()+15
                while time.monotonic() < deadline:
                    job = call("/automate", dict(action="view", name="office"))
                    if job["jobs"][0]["status"] == "done":
                        break
                    time.sleep(.2)
                assert "2100.50" in job["preview"] and len(job["history"]) == 1
                call("/automate", dict(action="pause", name="office"))
                print("::notice::Installed Studio ran a saved sales automation")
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
                text = call("/edit", {"name": "hello.slt"})["text"]
                call("/save", {"name": "copy.slt", "text": text})
                assert call("/edit", {"name": "copy.slt"})["text"] == text
                snapshot = call("/backup", {})["name"]
                assert call("/backups", {}) == [snapshot]
                copy = call("/restore", {"name": snapshot})["name"]
                assert (Path(folder) / copy).is_file()
                call("/benchmark", dict(name="copy.slt", workers=1, batch=64))
                deadline = time.monotonic()+60
                while time.monotonic() < deadline:
                    state = call("/view", {})
                    if state["status"] != "running":
                        break
                    time.sleep(.1)
                assert state["status"] == "completed" and len(state["samples"]) == 3
                history = call("/history", {})
                assert len(history) == 5 and history[0]["median_ms"] == state["median_ms"]
                print("::notice::Installed Studio passed assets, resume, editor, backup, restore, benchmark and history")
            finally:
                proc.terminate()


if __name__ == "__main__":
    check()
    if os.environ.get("GITHUB_ACTIONS") == "true" and sys.platform == "win32" and sys.version_info[:2] == (3, 12):
        subprocess.run([sys.executable, "-I", str(Path(__file__).with_name("check_builder_browser.py"))],
                       check=True, timeout=70)
        subprocess.run([sys.executable, "-I", str(Path(__file__).with_name("check_home_browser.py"))],
                       check=True, timeout=100)
