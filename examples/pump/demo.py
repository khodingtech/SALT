"""Single-writer pump simulation. No hardware input, network service or device commands."""
import argparse
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import webbrowser

if __name__ == "__main__":
    source = Path(__file__).resolve().parents[2] / "src"
    if (source / "salt_runtime").is_dir():
        sys.path.insert(0, str(source))

from salt_runtime import SALT, __version__
from salt_runtime.services.structure import ref, step

# Fictional thresholds chosen to illustrate transitions, never equipment specifications.
TEMP_LIMIT, FLOW_LIMIT, CONFIRM = 80, 20, 2
RULES = ("heat", "flow", "signal")
SCENARIOS = {
    "heat": ("Overheating", [52, 55, 63, 74, 81, 87, 89, 85, 78, 71, 62, 55],
             [48, 47, 46, 49, 46, 45, 44, 46, 44, 46, 48, 47]),
    "flow": ("Low flow", [52, 54, 53, 54, 57, 60, 62, 63, 57, 56, 53, 51],
             [51, 49, 41, 29, 19, 14, 10, 13, 22, 34, 43, 48]),
    "signal": ("Signal loss", [52, 58, 73, 81, 85, None, None, 78, 70, 62, 56, 51],
               [48, 46, 48, 42, 45, None, None, 48, 49, 47, 49, 45]),
    "spike": ("Brief spike", [51, 55, 57, 56, 58, 84, 60, 52, 51, 54, 53, 51],
              [48, 46, 46, 48, 49, 44, 46, 48, 45, 48, 47, 48]),
}

# The reserved frame binds the exact input to its sequence number before any
# notification is written. A retry can safely repeat the event IDs after a crash.
def plan(retrying):
    steps = [] if retrying else [
        step("reserve", "state.put", key="pump", value=ref("inputs.pending"),
             expected_version=ref("inputs.version"))]
    publish = step("notify", "events.publish_many", events=ref("inputs.events"))
    publish["when"] = {"ref": "inputs.changed", "equals": True}
    steps += [publish, step("finish", "state.put", key="pump", value=ref("inputs.final"),
                            expected_version=ref("inputs.reserved_version"))]
    return dict(version=1, steps=steps, output="finish")


def transition(previous, reading):
    missing = None in (reading["temp"], reading["flow"])
    active = dict(previous["active"])
    streak = dict(previous["streak"])
    changes = []
    for rule in RULES:
        if missing and rule != "signal":
            # Unknown conditions cannot close an existing fault.
            streak[rule] = 0
            continue
        if rule == "signal":
            abnormal = missing
        elif rule == "heat":
            abnormal = reading["temp"] >= TEMP_LIMIT
        else:
            abnormal = reading["flow"] < FLOW_LIMIT
        streak[rule] = streak[rule] + 1 if abnormal != active[rule] else 0
        required = 1 if rule == "signal" and abnormal else CONFIRM
        if streak[rule] >= required:
            active[rule] = abnormal
            streak[rule] = 0
            kind = "opened" if abnormal else "cleared"
            changes.append(dict(topic="pump." + kind,
                                event_id=f"pump-01-{reading['seq']}-{rule}-{kind}",
                                payload=dict(rule=rule, kind=kind, **reading)))
    return dict(**reading, active=active, streak=streak, changes=changes)


class Pump:
    """One ordered simulated stream per private SALT folder."""
    def __init__(self, folder):
        self.app = SALT(folder)

    def accept(self, seq, temp, flow):
        if type(seq) is not int or not 1 <= seq <= 1000000:
            raise ValueError("Expected a positive whole sample number.")
        for value in (temp, flow):
            if value is not None and (type(value) is not int or not 0 <= value <= 200):
                raise ValueError("Expected a simulated integer from 0 to 200 or a missing reading.")
        raw = dict(seq=seq, temp=temp, flow=flow)
        saved = self.app.state.get("pump")
        record = saved["value"] if saved else {}
        version = saved["version"] if saved else 0
        retrying = "pending" in record
        if retrying:
            frame = record["pending"]
            if any(frame[k] != v for k, v in raw.items()):
                raise ValueError("Replay the unfinished sample first.")
        else:
            last = record.get("last", dict(seq=0, active=dict.fromkeys(RULES, False),
                                           streak=dict.fromkeys(RULES, 0)))
            if seq == last["seq"] and all(last[k] == v for k, v in raw.items()):
                return last
            if seq != last["seq"] + 1:
                raise ValueError("Out of order, conflicting or skipped sample.")
            frame = transition(last, raw)
        inputs = dict(version=version, reserved_version=version if retrying else version+1,
                      pending=dict(pending=frame), final=dict(last=frame),
                      changed=bool(frame["changes"]), events=frame["changes"])
        result = self.app.pipeline(plan(retrying), inputs)
        if not result["ok"]:
            raise RuntimeError(f"{result['failed_step']} failed. Retry this sample. {result['error']}")
        return frame


def simulate(name, folder):
    title, temps, flows = SCENARIOS[name]
    pump = Pump(folder)
    frames = []
    for i, (temp, flow) in enumerate(zip(temps, flows), 1):
        frames.append(pump.accept(i, temp, flow))
        if i == 6:
            # Reopen the same store and resubmit the last reading as after a restart.
            pump = Pump(folder)
            before = pump.app.state.get("pump")
            if pump.accept(i, temp, flow) != frames[-1] or before != pump.app.state.get("pump"):
                raise RuntimeError("Replay changed the checkpoint.")
    expected = [item for frame in frames for item in frame["changes"]]
    queued = pump.app.events.pending(limit=50)
    if [{k: row[k] for k in ("event_id", "topic", "payload")} for row in queued] != expected:
        raise RuntimeError("Unexpected event log.")
    db = pump.app.monitor.snapshot(verify=True)["databases"]["app"]
    if db["status"] != "ok" or db["events"] != db["pending"] or db["events"] != len(expected):
        raise RuntimeError("Monitor check failed.")
    return dict(title=title, frames=frames, messages=db["events"], health=db["status"],
                restart=6, replayed=1)


def run():
    with TemporaryDirectory(prefix="SALT pump ") as folder:
        cases = {name: simulate(name, Path(folder)/name) for name in SCENARIOS}
    return dict(version=__version__, cases=cases, temperature=TEMP_LIMIT,
                flow=FLOW_LIMIT, confirm=CONFIRM)


def render(data):
    if __package__ == "pump_example":
        from importlib.resources import files
        template = files("pump_example").joinpath("dashboard.html").read_text(encoding="utf-8")
    else:
        template = Path(__file__).with_name("dashboard.html").read_text(encoding="utf-8")
    return template.replace("%%DATA%%", json.dumps(data, separators=(",", ":")).replace("<", "\\u003c"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--open", action="store_true", help="Open the local replay in your browser.")
    parser.add_argument("--json", action="store_true", help="Print the simulated readings and events.")
    args = parser.parse_args()
    data = run()
    if args.json:
        print(json.dumps(data))
        return
    folder = Path("benchmark-results")
    folder.mkdir(exist_ok=True)
    path = (folder / "SALT-Pump.html").resolve()
    path.write_text(render(data), encoding="utf-8")
    print("Open", path)
    if args.open:
        webbrowser.open(path.as_uri())


if __name__ == "__main__":
    main()
