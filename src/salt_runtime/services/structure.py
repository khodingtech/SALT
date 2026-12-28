"""SALT Structure templates for trusted, local workflow projects."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from .connect import Connect
from ..shield.validation import load_document


def ref(path):
    return {"$ref": path}


def step(name, method, **params):
    return dict(id=name, method=method, params=params)


def template(kind):
    if kind == "business":
        inputs = dict(question="Which branch had the highest total sales?", records=[
            dict(id="001", branch="Acornhoek", sales="1200.50", units=3),
            dict(id="002", branch="Polokwane", sales="1800.00", units=5),
            dict(id="003", branch="Acornhoek", sales="900.00", units=2)])
        steps = [
            step("load", "data.import_records", dataset="orders", key="id",
                 records=ref("inputs.records"), atomic=True,
                 schema=dict(id="text", branch="text", sales="money", units="uint")),
            step("report", "compute.summarize", dataset="orders", columns=["sales", "units"],
                 group_by="branch", use_cache=True),
            step("answer", "data.answer", dataset="orders", question=ref("inputs.question")),
            step("vector", "rag.embed", text=ref("answer.answer")),
            step("save", "state.put", key="last_report", value=dict(
                report=ref("report.results"), answer=ref("answer.answer"),
                vector=ref("vector"), revision=ref("answer.revision"),
                cache=ref("report.cache"))),
        ]
        steps[1]["require"] = dict(ref="load.rejected", equals=0)
        output = "answer"
    elif kind == "machine":
        inputs = dict(device="pump-01", event_id="reading-001", fault=True, temperature=78)
        steps = [
            step("reading", "state.put", key=ref("inputs.device"), value=ref("inputs")),
            step("alert", "events.publish", topic="maintenance",
                 event_id=ref("inputs.event_id"), payload=ref("inputs")),
            step("health", "monitor.snapshot"),
        ]
        steps[1]["when"] = dict(ref="inputs.fault", equals=True)
        output = "health.databases.app"
    elif kind == "documents":
        inputs = dict(source="shop-handbook",
                      passage="Stock is checked on Fridays. Returns require a receipt within 14 days.",
                      question="When is stock checked?")
        steps = [
            step("index", "rag.index", source=ref("inputs.source"), text=ref("inputs.passage")),
            step("answer", "rag.answer", question=ref("inputs.question")),
        ]
        output = "answer"
    else:
        raise ValueError("Choose business, machine or documents.")
    return dict(version=1, steps=steps, output=output), inputs


MAIN = '''"""Run this example with the SALT package installed."""
import json
from pathlib import Path
from salt_runtime.services.structure import execute

root = Path(__file__).resolve().parent
result = execute(root/"salt.json", "app", root/"pipelines/main.json", root/"inputs/sample.json")
print(json.dumps(result, indent=2))
if not result["ok"]:
    raise SystemExit(1)
'''

TEST = '''import tempfile
from pathlib import Path
import unittest

from salt_runtime import Connect
from salt_runtime.shield.validation import load_document

ROOT = Path(__file__).resolve().parents[1]


class SmokeTest(unittest.TestCase):
    def test_isolated(self):
        methods = Connect.load(ROOT/"salt.json").permissions()["app"]
        with tempfile.TemporaryDirectory() as folder:
            router = Connect().register("app", folder, methods=methods)
            result = router.pipeline("app", load_document(ROOT/"pipelines/main.json"),
                                     load_document(ROOT/"inputs/sample.json"))
            self.assertTrue(result["ok"], result)
'''


def create(directory, kind):
    plan, inputs = template(kind)
    methods = sorted({s["method"] for s in plan["steps"]} | {"monitor.snapshot", "state.get"})
    if kind == "machine":
        methods.extend(["events.pending", "events.ack"])
    config = dict(version=1, products=dict(app=dict(folder="var/app", methods=methods)))
    root = Path(directory)
    root.mkdir(parents=True, exist_ok=False)
    files = {
        "salt.json": config, "pipelines/main.json": plan, "inputs/sample.json": inputs,
        "main.py": MAIN, "tests/test_app.py": TEST,
        "services/__init__.py": '"""Application decisions belong here."""\n',
        "adapters/__init__.py": '"""Local source and device adapters belong here."""\n',
        "docs/README.md": "Record your field names, units and allowed inputs here.\n",
        "README.md": (f"# SALT {kind} starter\n\nRun python main.py with SALT installed. "
                      "Change inputs/sample.json to use your own fictional test values. "
                      "Keep IDs stable for retries and choose new IDs for new facts. "
                      "Run python -m unittest discover -s tests in this directory. "
                      "Review salt.json before enabling a new service. "
                      "Keep private inputs outside version control.\n"),
        ".gitignore": "var/\n.env\n.venv/\n__pycache__/\ninputs/*\n!inputs/sample.json\n",
    }
    for name, content in files.items():
        path = root/name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(content if isinstance(content, str) else json.dumps(content, indent=2)+"\n")
    (root/"var").mkdir()


def execute(project, product, pipeline, inputs=None, *, dry_run=False):
    plan = load_document(pipeline)
    values = load_document(inputs) if inputs else {}
    return Connect.load(project).pipeline(product, plan, values, dry_run=dry_run)


def showcase():
    with TemporaryDirectory() as tmp:
        for kind in ("business", "machine"):
            root = Path(tmp)/kind
            create(root, kind)
            result = execute(root/"salt.json", "app", root/"pipelines/main.json", root/"inputs/sample.json")
            if not result["ok"]:
                raise ValueError(f"Stopped at {result['failed_step']}")
            yield kind, result
