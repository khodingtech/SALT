"""Run with the installed wheel in an isolated environment, optionally with Node."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import sysconfig
import tempfile


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--node", action="store_true")
    options = parser.parse_args()
    script = "salt-services.exe" if sys.platform == "win32" else "salt-services"
    exe = Path(sysconfig.get_path("scripts")) / script
    with tempfile.TemporaryDirectory() as tmp:
        def call(method, **params):
            raw = json.dumps({"method": method, "params": params}).encode()
            reply = subprocess.check_output([str(exe), "--folder", "test app"],
                                            cwd=tmp, input=raw, timeout=20)
            return json.loads(reply)["result"]

        assert "events.pending" in call("catalog")
        assert call("ask", question="What is SALT?")["topic"] == "purpose"
        assert call("events.publish", topic="meter", event_id="test-1", payload=23.0)["created"]
        if options.node:
            adapter = Path(__file__).resolve().parents[1] / "integrations/node/salt.mjs"
            program = """
                const {connect} = await import(process.argv[1]);
                const call = connect("test app", {python:process.argv[2]});
                const [event] = await call("events.pending");
                if (event.payload !== 23) throw Error("Unexpected reading");
                await call("state.put", {key:"sample", value:event.payload});
                await call("events.ack", {event_id:event.event_id});
            """
            subprocess.run(["node", "--input-type=module", "-e", program,
                            adapter.as_uri(), sys.executable], cwd=tmp, check=True, timeout=45)
            assert call("state.get", key="sample")["value"] == 23
            assert call("events.pending") == []
        else:
            assert call("events.pending")[0]["payload"] == 23
        print("Installed SALT services passed. Node integration checked:", options.node)


if __name__ == "__main__":
    main()
