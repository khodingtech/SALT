"""One local supervisor with bounded views of real SALT state."""
from contextlib import closing
from datetime import datetime
from pathlib import Path
from statistics import median
import hashlib
import uuid
import shutil
import sqlite3
from tempfile import TemporaryDirectory
import threading
import time

from .resources import Monitor
from .workspace import EDITOR_BYTES, Workspace
from ..core.concurrent import orchestrate
from ..errors import ExecutionError, InvalidWorkload
from ..flow import run
from ..sdk import validate
from ..shield.validation import FILE_BYTES, integer, load_document


class Studio:
    def __init__(self, folder, database):
        self.folder = Path(folder).resolve(strict=True)
        if not self.folder.is_dir():
            raise ValueError("expected a workload directory")
        self.db = Path(database).resolve()
        self.monitor = Monitor()
        self.files = Workspace(self.folder, self.db)
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.thread = None
        self.log = []
        self.current = dict(status="idle")
        self.outputs = {}

    def library(self):
        return sorted(p.name for p in self.folder.iterdir()
                      if p.name.endswith((".slt", ".flow.json")) and not p.is_symlink()
                      and p.is_file() and p.resolve().parent == self.folder and p.resolve() != self.db)

    def record(self, message):
        self.log.insert(0, [datetime.now().strftime("%H:%M:%S"), message])
        del self.log[50:]

    def edit(self, name):
        if name not in self.library():
            raise ValueError("unknown workload")
        with (self.folder / name).open("rb") as stream:
            raw = stream.read(EDITOR_BYTES+1)
        if len(raw) > EDITOR_BYTES:
            raise ValueError("editor limit")
        return raw.decode("utf-8")

    def snapshot(self, source=None):
        with self.lock:
            if self.current["status"] in ("running", "stopping"):
                raise ValueError("busy")
            name = self.files.snapshot(source)
            self.record(("Restored " if source else "Created backup ") + name)
            return name

    def retry(self, attempt):
        if not isinstance(attempt, str) or not attempt:
            raise ValueError("unknown run")
        row = next((r for r in self.files.recent() if r.get("attempt") == attempt), None)
        if not row or row.get("benchmark") or row.get("status") not in ("stopped", "failed"):
            raise ValueError("not retryable")
        if not row.get("digest") or not (row.get("job_id") or row.get("flow_id")):
            raise ValueError("missing workload identity")
        self.start(row["name"], row["workers"], row["batch"], expected=row["digest"])

    def start(self, name, workers=2, batch=64, *, benchmark=False, expected=None):
        if type(benchmark) is not bool:
            raise ValueError("invalid mode")
        integer("workers", workers, high=8)
        integer("batch", batch, high=100000)
        with self.lock:
            if self.current["status"] in ("running", "stopping"):
                raise ValueError("busy")
            if name not in self.library():
                raise ValueError("unknown workload")
            # Use the same immutable copy for validation and execution.
            with (self.folder / name).open("rb") as stream:
                raw = stream.read(FILE_BYTES + 1)
            if len(raw) > FILE_BYTES:
                raise InvalidWorkload("file exceeds limit")
            digest = hashlib.sha256(raw).hexdigest()
            if expected is not None and expected != digest:
                raise InvalidWorkload("Workload changed. Review it before starting a new run.")
            self.stop.clear()
            self.outputs = {}
            self.current = dict(status="running", digest=digest, attempt=uuid.uuid4().hex,
                                name=name, start=time.monotonic(),
                                workers=workers, batch=batch, benchmark=benchmark)
            self.record(("Benchmarking " if benchmark else "Started ") + name)
            self.thread = threading.Thread(target=self._execute, args=(name, raw, workers, batch, benchmark))
            self.thread.start()

    def cancel(self):
        with self.lock:
            if self.current["status"] == "running":
                self.current["status"] = "stopping"
                self.stop.set()
                self.record("Stop requested")

    def _progress(self, wave, reports):
        with self.lock:
            self.current.update(active=list(wave), finished=list(reports))

    def _trial(self, path, database, info, workers, batch):
        final = {}
        if info["kind"] == "flow":
            report = run(path, database, parallel=workers, batch_size=batch,
                         _cancel=self.stop, _progress=self._progress)
            outputs = report["outputs"]
            final.update(finished=list(report["steps"]), steps=report["steps"])
        else:
            report = orchestrate(path, database, workers=workers, batch_size=batch,
                                 heartbeat_interval=7.5, _cancel=self.stop)
            outputs = {"Results": report["results"]}
            final.update(replays=report["replay_attempts"],
                         stats=report["telemetry"]["workers"],
                         new=report["telemetry"]["newly_completed"])
        return outputs, final

    def _execute(self, name, raw, workers, batch, benchmark):
        final = {}
        outputs = {}
        try:
            with TemporaryDirectory() as tmp:
                path = Path(tmp) / "input.json"
                path.write_bytes(raw)
                info = validate(path, workflow=name.endswith(".flow.json"))
                if info["kind"] == "flow":
                    steps = load_document(path)["steps"]
                    info["dependencies"] = {n: step.get("needs", []) for n, step in steps.items()}
                with self.lock:
                    self.current.update(info)
                samples = []
                for trial in range(3 if benchmark else 1):
                    if self.stop.is_set():
                        raise ExecutionError("cancelled", "stop requested")
                    database = Path(tmp) / f"trial-{trial}.db" if benchmark else self.db
                    if benchmark:
                        with self.lock:
                            self.current.update(trial=trial+1, samples=samples.copy(), finished=[])
                    started = time.perf_counter()
                    values, final = self._trial(path, database, info, workers, batch)
                    if benchmark:
                        samples.append(round((time.perf_counter()-started)*1000, 3))
                        if trial and values != outputs:
                            raise ExecutionError("result_mismatch", "benchmark outputs differ")
                    outputs = values
                if benchmark:
                    final.update(samples=samples, median_ms=median(samples))
            status = "completed"
        except ExecutionError as exc:
            status = "stopped" if exc.code == "cancelled" else "failed"
            final["error"] = exc.code
        except Exception as exc:
            status = "failed"
            final["error"] = ("invalid_workload" if isinstance(exc, InvalidWorkload)
                              else "storage_error" if isinstance(exc, (sqlite3.Error, OSError))
                              else "execution_error")
        with self.lock:
            self.outputs = outputs if status == "completed" else {}
            self.current.update(final, active=[], status=status,
                                elapsed=time.monotonic()-self.current["start"])
            try:
                self.files.remember(self.current, sum(map(len, self.outputs.values())))
            except (OSError, ValueError, RecursionError):
                self.current["history_error"] = True
                self.record("History unavailable")
            self.record(name + " · " + status + " " + final.get("error", ""))

    def view(self, offset=0):
        integer("offset", offset, low=0, high=100000)
        with self.lock:
            state = self.current.copy()
            state.update(resources=self.monitor.read(), log=self.log.copy(), library=self.library(), database=self.db.name,
                         free=shutil.disk_usage(self.folder).free)
            if "start" in state:
                state.setdefault("elapsed", time.monotonic()-state.pop("start"))
            outputs = self.outputs
        state["count"] = sum(map(len, outputs.values()))
        page = []
        for label, values in outputs.items():
            take = values[offset:offset+20-len(page)]
            page.extend([label, offset+i, value] for i, value in enumerate(take))
            offset = max(0, offset-len(values))
            if len(page) == 20:
                break
        state["rows"] = page
        if "job_id" in state and not state["benchmark"] and self.db.is_file():
            try:
                with closing(sqlite3.connect(self.db.as_uri()+"?mode=ro", uri=True,
                                             timeout=.2)) as db:
                    rows = db.execute("""SELECT status,owner,count(*) FROM tasks
                        WHERE job=? GROUP BY status,owner""", (state["job_id"],)).fetchall()
                state["done"] = sum(n for status, _, n in rows if status == "done")
                state["claims"] = [[owner, n] for status, owner, n in rows if status == "claimed"]
            except sqlite3.OperationalError:
                state["refresh_pending"] = True
        return state
