"""Local workflow design, validated exports and disposable test runs."""
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from threading import Lock
from time import perf_counter

from ..services import SALT
from ..services.pipeline import run
from ..services.structure import template
from ..shield.validation import load_document
from .workspace import EDITOR_BYTES

SUFFIX = ".pipeline.json"
NAME = re.compile(r"[A-Za-z0-9_-]{1,64}")
# Only explicitly reviewed operations can be used by browser workflows.
DEFAULTS = {
    "data.import_records": ("Load records", dict(dataset="orders", records={"$ref": "inputs.records"},
                            key="id", atomic=True, schema=dict(id="text", branch="text", sales="money", units="uint"))),
    "data.import_csv": ("Load CSV", dict(dataset="orders", text={"$ref": "inputs.csv"}, key="id", atomic=True,
                         schema=dict(id="text", branch="text", sales="money", units="uint"))),
    "sales.inspect": ("Check sales columns", dict(text={"$ref": "inputs.csv"})),
    "sales.analyze": ("Check sales and totals", dict(text={"$ref": "inputs.csv"})),
    "data.answer": ("Answer a question", dict(dataset="orders", question={"$ref": "inputs.question"})),
    "compute.summarize": ("Summarize sales", dict(dataset="orders", columns=["sales", "units"],
                          group_by="branch", use_cache=True)),
    "data.top": ("Rank records", dict(dataset="orders", column="sales", limit=3)),
    "data.rows": ("Read records", dict(dataset="orders", limit=10)),
    "data.issues": ("Inspect issues", dict(import_id={"$ref": "load.import_id"})),
    "rag.embed": ("Create embedding", dict(text={"$ref": "answer.answer"})),
    "compute.embed_many": ("Embed texts", dict(texts=["Stock report", "Sales report"])),
    "rag.index": ("Index a document", dict(source="guide", text="Stock is checked on Fridays.")),
    "rag.answer": ("Search documents", dict(question="When is stock checked?")),
    "state.put": ("Save a value", dict(key="latest", value={"$ref": "inputs"})),
    "state.get": ("Read a value", dict(key="latest")),
    "cache.put": ("Cache a value", dict(key="latest", value={"$ref": "inputs"}, ttl=300)),
    "cache.get": ("Read cache", dict(key="latest")),
    "cache.stats": ("Inspect cache", {}),
    "events.publish": ("Send an alert", dict(topic="maintenance", event_id="alert-01",
                       payload={"$ref": "inputs"})),
    "events.pending": ("Check pending alerts", dict(limit=10)),
    "monitor.snapshot": ("Check health", {}),
}


def valid_name(name):
    return (type(name) is str and NAME.fullmatch(name) and
            not re.fullmatch(r"CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9]", name, re.I))


class Builder:
    def __init__(self, workspace):
        self.workspace = workspace
        self.lock = Lock()

    def files(self):
        return sorted(p.name[:-len(SUFFIX)] for p in self.workspace.folder.glob("*"+SUFFIX)
                      if p.name.endswith(SUFFIX) and valid_name(p.name[:-len(SUFFIX)])
                      and not p.is_symlink() and p.is_file() and p.stat().st_size <= EDITOR_BYTES
                      and p.resolve() != self.workspace.db)

    def config(self):
        catalog = SALT.catalog()
        methods = {k: dict(title=t, params=p, help=catalog[k]) for k, (t, p) in DEFAULTS.items()}
        templates = {}
        for kind in ("business", "machine", "documents"):
            plan, inputs = template(kind)
            templates[kind] = dict(plan=plan, inputs=inputs)
        return dict(methods=methods, templates=templates, files=self.files())

    def request(self, request):
        action = request["action"]
        if action == "config":
            return self.config()
        if action not in ("load", "save", "check", "test"):
            raise ValueError("Choose a builder action.")
        name = request.get("name")
        if action in ("load", "save"):
            if not valid_name(name):
                raise ValueError("Use 1 to 64 letters, digits, hyphens or underscores.")
            path = self.workspace.folder / (name + SUFFIX)
            if path.resolve() == self.workspace.db or path.is_symlink():
                raise ValueError("Choose a different filename.")
        if action == "load":
            if name not in self.files():
                raise ValueError("Select a saved workflow.")
            plan = load_document(path)
        else:
            plan = request["plan"]
        raw = json.dumps(plan, ensure_ascii=False, indent=2).encode()
        if len(raw) > EDITOR_BYTES:
            raise ValueError("Keep the formatted workflow under 256 KiB.")
        if not self.lock.acquire(blocking=False):
            raise ValueError("A test is already running. Try again shortly.")
        try:
            with TemporaryDirectory(prefix="salt-test-") as tmp:
                app = SALT(Path(tmp)/"product")
                start = perf_counter()
                inputs = None if action in ("load", "save") else request.get("inputs", {})
                result = run(app, DEFAULTS, plan, inputs,
                             dry_run=action != "test", inspect_steps=action == "test")
                if action == "test":
                    result["elapsed_ms"] = round(1000 * (perf_counter() - start), 2)
                    return result
            if action == "load":
                return dict(plan=plan)
            if action == "save":
                with TemporaryDirectory(dir=self.workspace.folder) as tmp:
                    draft = Path(tmp)/"plan"
                    draft.write_bytes(raw)
                    path.hardlink_to(draft)
                return dict(files=self.files())
            return result
        finally:
            self.lock.release()
