"""Two private product folders and a single shared workflow for the demo."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
from salt_runtime import Connect

PLAN = json.loads((HERE / "post.json").read_text(encoding="utf-8"))
METHODS = ["events.pending", "events.ack", "events.publish", "events.publish_many",
           "data.import_records", "data.answer", "data.rows", "monitor.snapshot"]


def setup(root):
    project = root / "salt.json"
    products = {p: {"folder": p, "methods": METHODS} for p in ("shop", "accounts")}
    with project.open("x", encoding="utf-8") as stream:
        json.dump(dict(version=1, products=products), stream)
    return project


def post(client, product, topic, delivery, records):
    reply = client.pipeline(product, PLAN, dict(topic=topic, delivery=delivery, records=records))
    if not reply["ok"]:
        raise RuntimeError((reply["failed_step"], reply["error"]))
    return reply["output"]
