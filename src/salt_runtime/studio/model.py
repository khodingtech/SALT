"""One local supervisor with bounded views of real SALT state."""
from contextlib import closing
from datetime import datetime
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory
import threading
import time

from ..core.concurrent import orchestrate
from ..errors import ExecutionError, InvalidWorkload
from ..flow import run
from ..sdk import validate
from ..shield.validation import FILE_BYTES, integer


class Studio:
    def __init__(self, folder, database):
        self.folder = Path(folder).resolve(strict=True)
        if not self.folder.is_dir():
            raise ValueError("expected a workload directory")
        self.db = Path(database).resolve()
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

    def start(self, name, workers=2, batch=64):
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
            self.stop.clear()
            self.outputs = {}
            self.current = dict(status="running", name=name, start=time.monotonic(),
                                workers=workers, batch=batch)
            self.record("Started " + name)
            self.thread = threading.Thread(target=self._execute, args=(name, raw, workers, batch))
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

    def _execute(self, name, raw, workers, batch):
        final = {}
        outputs = {}
        try:
            with TemporaryDirectory() as tmp:
                path = Path(tmp) / "input.json"
                path.write_bytes(raw)
                info = validate(path, workflow=name.endswith(".flow.json"))
                with self.lock:
                    self.current.update(info)
                if info["kind"] == "flow":
                    report = run(path, self.db, parallel=workers, batch_size=batch,
                                 _cancel=self.stop, _progress=self._progress)
                    outputs = report["outputs"]
                    final.update(finished=list(report["steps"]), steps=report["steps"])
                else:
                    report = orchestrate(path, self.db, workers=workers, batch_size=batch,
                                         heartbeat_interval=7.5, _cancel=self.stop)
                    outputs = {"Results": report["results"]}
                    final.update(replays=report["replay_attempts"],
                                 stats=report["telemetry"]["workers"],
                                 new=report["telemetry"]["newly_completed"])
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
            self.outputs = outputs
            self.current.update(final, active=[], status=status,
                                elapsed=time.monotonic()-self.current["start"])
            self.record(name + " · " + status + " " + final.get("error", ""))

    def view(self, offset=0):
        integer("offset", offset, low=0, high=100000)
        with self.lock:
            state = self.current.copy()
            state.update(log=self.log.copy(), library=self.library(), database=self.db.name,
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
        if "job_id" in state and self.db.is_file():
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
