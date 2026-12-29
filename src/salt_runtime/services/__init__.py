"""Local services for trusted applications and data-collection gateways."""
from pathlib import Path

from ..sdk import Client, validate
from .data import Data
from .cache import Cache
from .compute import Compute
from .monitor import Monitor
from .rag import Knowledge
from .connect import Connect
from .storage import ConflictError, Events, State

__all__ = ["SALT", "ConflictError", "Connect"]


class SALT:
    """One private folder per application. No server, background thread or sign-in."""

    def __init__(self, folder):
        if not folder:
            raise ValueError("Choose a private application folder.")
        self.folder = Path(folder).absolute()
        self.monitor = Monitor(self.folder)
        self.rag = Knowledge(self.folder / "knowledge.db")
        self.data = Data(self.folder / "data.db")
        self.cache = Cache(self.data)
        self.compute = Compute(self.data)
        self.state = State(self.folder / "app.db")
        self.events = Events(self.folder / "app.db")

    @property
    def sales(self):
        from .sales import Sales
        return Sales()

    def pipeline(self, plan, inputs=None, *, dry_run=False):
        from .pipeline import run
        return run(self, self.catalog(), plan, inputs, dry_run=dry_run)

    @property
    def engine(self):
        """Host-only streaming operations. No paths are exposed to browser workflows."""
        from ..compute.engine import Engine
        return Engine()

    @property
    def jobs(self):
        """Original SDK client with a separate runtime database."""
        self.folder.mkdir(parents=True, exist_ok=True)
        return Client(self.folder / "jobs.db")

    def flow(self, path, *, parallel=1, batch_size=1):
        return self.jobs.flow(path, parallel=parallel, batch_size=batch_size)

    validate = staticmethod(validate)

    @staticmethod
    def ask(question):
        """Consult bundled SALT documentation only, loading the model on demand."""
        from ..ask import ask
        return ask(question)

    @staticmethod
    def catalog():
        """Describe local methods that are also callable through the JSON bridge."""
        return {
            "catalog": "List available bridge methods.",
            "monitor.snapshot": "Check local database health, resources and backlogs.",
            "compute.summarize": "Summarize up to eight numeric fields in one pass.",
            "compute.embed_many": "Embed a batch of texts, reusing exact repeats.",
            "cache.get": "Read an unexpired application value.",
            "cache.put": "Cache a JSON value for up to one day.",
            "cache.delete": "Remove one cached application value.",
            "cache.clear": "Clear cached app values or computed reports.",
            "cache.stats": "Count unexpired values, reports and their bytes.",
            "sales.inspect": "List sales CSV headers and count nonblank records.",
            "sales.analyze": "Check sales CSV text and answer a rand sales question.",
            "data.analyze": "Compute grouped totals, counts, ranges and means.",
            "data.top": "Get the highest or lowest rows for a column.",
            "events.publish_many": "Commit up to 1,000 events in one transaction.",
            "rag.vectors": "Page through indexed passages and sparse vectors.",
            "rag.embed": "Return a normalized sparse text vector.",
            "rag.index": "Index or replace a named text source.",
            "rag.search": "Retrieve ranked passages in one collection.",
            "rag.answer": "Return source sentences, citations and AI context.",
            "rag.delete": "Remove an indexed source.",
            "data.import_records": "Import a list of JSON records using a fixed schema.",
            "data.answer": "Calculate a supported question from accepted records.",
            "data.import_csv": "Validate CSV text and resume an insert-only import.",
            "data.status": "Read a saved import report by import ID.",
            "data.rows": "Page through accepted records in one dataset.",
            "data.issues": "Page through row errors for one import.",
            "state.get": "Read a JSON value and version by key.",
            "state.put": "Save a JSON value, optionally checking its version.",
            "events.publish": "Record an event with a stable ID.",
            "events.pending": "Read up to 50 unacknowledged events in commit order.",
            "events.latest": "Read the latest event for one topic.",
            "events.ack": "Acknowledge a processed event by ID.",
            "jobs.transform": "Checkpoint uppercase or sha256 operations on a list.",
            "ask": "Answer a question about SALT from its bundled documentation.",
        }
