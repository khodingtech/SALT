"""SALT local integration API v1."""
from pathlib import Path

from ..core.concurrent import orchestrate
from ..core.operations import identity
from ..core.serial import _execute_job, execute
from ..errors import ExecutionError, InvalidWorkload
from ..flow import _plan, run as run_flow
from ..shield.validation import MAX_ITEMS, integer, load_document, load_job, validate_job
from ..store import Store, StoreError

API_VERSION = 1
__all__ = ["API_VERSION", "Client", "validate", "InvalidWorkload", "ExecutionError",
           "StoreError"]


def validate(path, *, workflow=False):
    """Inspect a definition without executing it or opening a database."""
    if type(workflow) is not bool:
        raise ValueError("workflow must be boolean")
    if workflow:
        doc = load_document(path)
        waves = _plan(doc)
        return dict(kind="flow", flow_id=identity(doc), waves=waves)
    job = load_job(path)
    return dict(kind="job", job_id=identity(job), operation=job["operation"],
                total=len(job["items"]))


class Client:
    """A local database path shared across calls. Connections are per operation."""

    def __init__(self, database="salt.db"):
        if not database or str(database) == ":memory:":
            raise ValueError("a persistent database path is required")
        self.database = Path(database).absolute()

    def transform(self, operation, items, *, batch_size=1):
        """Process an in-memory list with the same checkpoints as a v1 file."""
        integer("batch_size", batch_size, high=MAX_ITEMS)
        if not isinstance(items, list) or len(items) > MAX_ITEMS:
            raise InvalidWorkload("expected a bounded list of strings")
        job = validate_job(dict(version=1, operation=operation, items=items.copy()))
        return _execute_job(job, self.database, batch_size=batch_size)

    def serial(self, path, *, batch_size=1):
        return execute(path, self.database, batch_size=batch_size)

    def run(self, path, *, workers=2, max_workers=4, adaptive=False,
            batch_size=None, schedule="fifo"):
        if type(adaptive) is not bool:
            raise ValueError("adaptive must be boolean")
        return orchestrate(path, self.database, workers=workers, max_workers=max_workers,
                           adaptive=adaptive, batch_size=batch_size, schedule=schedule,
                           heartbeat_interval=7.5)

    def flow(self, path, *, parallel=1, batch_size=1):
        return run_flow(path, self.database, parallel=parallel, batch_size=batch_size)

    def open_store(self, *, compact=False):
        """Explicitly enable Store, including migration of existing runtime files."""
        if type(compact) is not bool:
            raise ValueError("compact must be boolean")
        return Store(self.database, compact=compact)
