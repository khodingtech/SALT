"""Run saved SALT workflows on a local clock or on changes to a JSON file."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import sys
import threading
import time
import uuid

from . import SALT
from .pipeline import run, _size, MAX_BYTES
from .storage import _session, State
from ..shield.validation import _float, _object, _structure, integer

LIMIT = 256 * 1024
METHODS = frozenset("""
sales.inspect sales.analyze
data.import_records data.import_csv data.answer compute.summarize data.top data.rows
data.issues rag.embed compute.embed_many rag.index rag.answer state.put state.get
cache.put cache.get cache.stats events.publish events.pending monitor.snapshot
""".split())
SCHEMA = (
    """CREATE TABLE schedules (
        name TEXT PRIMARY KEY COLLATE NOCASE, plan TEXT, inputs TEXT, seconds INTEGER,
        digest TEXT, due REAL, paused INTEGER DEFAULT 0, status TEXT DEFAULT 'queued',
        run TEXT, attempt INTEGER DEFAULT 0, error TEXT, preview TEXT)""",
    """CREATE TABLE history (
        id INTEGER PRIMARY KEY, name TEXT, run TEXT, attempt INTEGER,
        started REAL, finished REAL, status TEXT, error TEXT, step TEXT)""",
    "CREATE INDEX history_by_name ON history(name,id)",
)


def _json(value):
    return json.dumps(value, allow_nan=False, ensure_ascii=False, separators=(",", ":"))


def _inputs(raw):
    if len(raw) > LIMIT:
        raise ValueError("Keep inputs within 256 KiB.")
    _structure(raw)
    value = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_object,
                       parse_float=_float, parse_constant=_float)
    if type(value) is not dict:
        raise ValueError("Use a JSON object for inputs.")
    return _json(value).encode().decode()


def _child(root, name):
    path = root / name
    if path.is_symlink() or path.resolve() != path:
        raise ValueError("Choose a private local folder without links.")
    return path


class _Receipts:
    """Replay finished steps. Commit state and its receipt in one transaction."""

    def __init__(self, app, token):
        self.path = app.folder / "app.db"
        self.token = token
        with _session(self.path, write=True) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS automation_steps (
                       run TEXT, step TEXT PRIMARY KEY, result TEXT)""")
            db.execute("DELETE FROM automation_steps WHERE run<>?", (token,))

    def save(self, db, step, value):
        _size(value, MAX_BYTES)
        db.execute("INSERT INTO automation_steps VALUES (?,?,?)",
                   (self.token, step, _json(value)))
        return value

    def __call__(self, step, method, target, args):
        with _session(self.path, write=method == "state.put") as db:
            old = db.execute("SELECT result FROM automation_steps WHERE run=? AND step=?",
                             (self.token, step)).fetchone()
            if old:
                return json.loads(old[0])
            if method == "state.put":
                return self.save(db, step, State._write(db, *State._prepare(**args)))
        # Other writers have their own transactions and stable keys. Repeating
        # one after a hard stop can refresh a TTL or change an import count.
        result = target(**args)
        with _session(self.path, write=True) as db:
            return self.save(db, step, result)


class Automate:
    """One local workspace. Jobs have separate private application databases."""

    def __init__(self, folder, *, clock=time.time):
        self.folder = Path(folder).resolve(strict=True)
        if not self.folder.is_dir():
            raise ValueError("Choose an existing workspace.")
        self.clock = clock
        self.warning = None
        from .connectors import Connectors
        self.connectors = Connectors(self)

    @property
    def root(self):
        return _child(self.folder, "salt-automate")

    def _db(self, write=False):
        return _session(_child(self.root, "schedule.db"), write=write,
                        application=0x534C5438, schema=SCHEMA)

    def _file(self, name):
        return _child(self.root, name + ".inputs.json")

    def _app(self, name):
        folder = _child(self.root, "job-" + name)
        for db in ("app.db", "data.db", "knowledge.db"):
            _child(folder, db)
        return SALT(folder)

    def create(self, name, plan, inputs, *, seconds=60, inbox=False):
        """Timers and single-file watches run immediately. Inboxes wait for delivery."""
        if type(inbox) is not bool:
            raise ValueError("Expected a boolean inbox option.")
        if (type(name) is not str or not re.fullmatch("[A-Za-z][A-Za-z0-9_-]{0,47}", name)
                or re.fullmatch("CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9]", name, re.I)):
            raise ValueError("Start with a letter. Use up to 48 letters, digits, - or _.")
        if inbox:
            seconds = 0
        elif seconds is not None:
            integer("seconds", seconds, low=10, high=86400)
        raw = _json(inputs).encode()
        data = _inputs(raw)
        spec = _json(plan)
        if len(spec.encode()) > LIMIT:
            raise ValueError("Keep the workflow within 256 KiB.")
        check = run(self._app(name), METHODS, plan, inputs, dry_run=True)
        if not check["ok"]:
            raise ValueError("Use true or false for " + check["issue"]["field"])
        with self._db(True) as db:
            if db.execute("SELECT 1 FROM schedules WHERE name=?", (name,)).fetchone():
                raise ValueError("Name already in use. Choose another.")
            if db.execute("SELECT count(*) FROM schedules").fetchone()[0] >= 32:
                raise ValueError("Limit of 32 schedules per workspace.")
            if inbox:
                from .connectors import register
                register(db, name, inputs)
                self.connectors.folder(name).mkdir()
                data = "{}"
            elif seconds is None:
                with self._file(name).open("xb") as f:
                    f.write(raw)
            db.execute("""INSERT INTO schedules(name,plan,inputs,seconds,digest,due,status)
                       VALUES(?,?,?,?,?,?,?)""", (name, spec, data, seconds, None, self.clock(),
                                                  "waiting" if inbox else "queued"))

    def view(self, name=None):
        with self._db() as db:
            jobs = [dict(row) for row in db.execute(
                "SELECT name,seconds,due,paused,status,attempt,error FROM schedules ORDER BY name")]
            result = dict(jobs=jobs, warning=self.warning)
            if name is not None:
                if name not in [j["name"] for j in jobs]:
                    raise ValueError("Choose a schedule.")
                if any(j["name"] == name and j["seconds"] == 0 for j in jobs):
                    from .connectors import summary
                    result["inbox"] = summary(db, name)
                result["history"] = [dict(r) for r in db.execute(
                    """SELECT run,attempt,started,finished,status,error,step FROM history
                       WHERE name=? ORDER BY id DESC LIMIT 100""", (name,))]
                result["preview"] = db.execute("SELECT preview FROM schedules WHERE name=?",
                                               (name,)).fetchone()[0]
            return result

    def control(self, name, action):
        with self._db(True) as db:
            job = db.execute("SELECT * FROM schedules WHERE name=?", (name,)).fetchone()
            if not job:
                raise ValueError("Choose a schedule.")
            if action in ("pause", "resume"):
                db.execute("UPDATE schedules SET paused=? WHERE name=?", (action == "pause", name))
            elif action == "skip" and job["seconds"] == 0 and job["status"] == "failed":
                from .connectors import finish
                finish(db, job, "skipped", job["error"])
                db.execute("""UPDATE schedules SET status='waiting',run=NULL,inputs='{}',
                           error=NULL,attempt=0 WHERE name=?""", (name,))
            elif action == "now" and job["seconds"] != 0 and job["status"] != "running":
                # Discard the retry cursor only when explicitly starting fresh.
                db.execute("""UPDATE schedules SET paused=0,run=NULL,attempt=0,status='queued',
                           error=NULL,due=? WHERE name=?""", (self.clock(), name))
            elif action == "retry" and job["status"] == "failed":
                db.execute("""UPDATE schedules SET paused=0,status='retrying',attempt=0,due=?
                           WHERE name=?""", (self.clock(), name))
            else:
                raise ValueError("Check the current schedule status.")

    def request(self, body):
        name, action = body.get("name"), body["action"]
        if name is not None and type(name) is not str:
            raise ValueError("Choose a schedule.")
        if action == "create":
            self.create(name, body["plan"], body["inputs"], seconds=body.get("seconds", 60),
                        inbox=body.get("inbox", False))
        elif action != "view":
            self.control(name, action)
        return self.view(name)

    def _claim(self, name):
        now = self.clock()
        with self._db(True) as db:
            j = dict(db.execute("SELECT * FROM schedules WHERE name=?", (name,)).fetchone())
            if j["paused"] or j["status"] == "failed":
                return
            if j["status"] == "running":
                db.execute("""UPDATE history SET status='interrupted',finished=?
                           WHERE name=? AND status='running'""", (now, name))
                if j["attempt"] >= 3:
                    from .connectors import finish
                    finish(db, j, "failed", "interrupted")
                    db.execute("UPDATE schedules SET status='failed',error='interrupted' WHERE name=?",
                               (name,))
                    return
            elif j["run"] or j["seconds"]:
                if j["due"] > now:
                    return
            elif j["seconds"] is None:
                try:
                    path = self._file(name)
                    if not path.is_file():
                        raise ValueError
                    with path.open("rb") as stream:
                        raw = stream.read(LIMIT + 1)
                    digest = hashlib.sha256(raw).hexdigest()
                    if digest == j["digest"] and j["status"] != "queued":
                        if j["error"]:
                            db.execute("UPDATE schedules SET error=NULL WHERE name=?", (name,))
                        return
                    j["inputs"] = _inputs(raw)
                    j["digest"] = digest
                except (ValueError, OSError, RecursionError):
                    if j["error"] != "invalid_file":
                        db.execute("UPDATE schedules SET error='invalid_file' WHERE name=?", (name,))
                    return
            j["run"] = j["run"] or uuid.uuid4().hex
            if j["seconds"] == 0:
                from .connectors import claim
                if not claim(db, j):
                    return
            j["attempt"] += 1
            db.execute("""UPDATE schedules SET status='running',run=:run,attempt=:attempt,
                       inputs=:inputs,digest=:digest,error=NULL,preview=NULL WHERE name=:name""", j)
            db.execute("""INSERT INTO history(name,run,attempt,started,status)
                       VALUES(?,?,?,?,'running')""", (name, j["run"], j["attempt"], now))
            db.execute("""DELETE FROM history WHERE name=? AND id NOT IN
                       (SELECT id FROM history WHERE name=? ORDER BY id DESC LIMIT 100)""", (name, name))
            return j

    def _execute(self, j):
        try:
            app = self._app(j["name"])
            report = run(app, METHODS, json.loads(j["plan"]), json.loads(j["inputs"]),
                         _invoke=_Receipts(app, j["run"]))
            preview = _json(report["output"]) if report["ok"] else None
            if not report["ok"] and "issue" in report:
                preview = _json(report["issue"])
            if preview and len(preview) > 4096:
                preview = preview[:4096] + "…"
        except (sqlite3.Error, OSError):
            report, preview = dict(error="storage_error"), None
        except (ValueError, TypeError, RecursionError):
            report, preview = dict(error="invalid_request"), None
        except Exception:
            # Do not expose payloads or let a single unexpected job stop its peers.
            report, preview = dict(error="execution_error"), None
        now, error, step = self.clock(), report.get("error"), report.get("failed_step")
        status = "failed" if error else "done"
        due = now + (j["seconds"] or 0)
        if error == "storage_error" and j["attempt"] < 3:
            status = "retrying"
            due = now + (5 if j["attempt"] == 1 else 15)
        with self._db(True) as db:
            if j["seconds"] == 0:
                from .connectors import finish
                finish(db, j, status, error, preview)
            db.execute("""UPDATE history SET finished=?,status=?,error=?,step=?
                       WHERE name=? AND status='running'""", (now, status, error, step, j["name"]))
            db.execute("""UPDATE schedules SET status=?,error=?,preview=?,due=?,run=?,attempt=?
                       WHERE name=?""", (status, error, preview, due, j["run"] if error else None,
                                         j["attempt"] if error else 0, j["name"]))

    def tick(self):
        """Poll once. A separate SQLite writer lock is released on process death."""
        if not _child(self.root, "schedule.db").exists():
            return 0
        count = 0
        with _session(_child(self.root, "worker.db"), write=True, application=0x534C5439, schema=()):
            with self._db() as db:
                jobs = db.execute("SELECT name,seconds FROM schedules WHERE paused=0 AND status!='failed' ORDER BY due").fetchall()
            for name, seconds in jobs:
                if seconds == 0:
                    self.connectors.scan(name)
                job = self._claim(name)
                if job:
                    self._execute(job)
                    count += 1
        return count

    def worker(self, stop):
        while not stop.is_set():
            try:
                self.tick()
                self.warning = None
            except (ValueError, sqlite3.Error, OSError):
                if not self.warning:
                    self.warning = "Check workspace access or another running worker."
                    print(self.warning, file=sys.stderr)
            stop.wait(2)


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["worker", "tick", "list", "history", "pause",
                                           "resume", "retry", "now", "skip"])
    parser.add_argument("name", nargs="?")
    parser.add_argument("--folder", default=".")
    args = parser.parse_args()
    try:
        engine = Automate(args.folder)
        if args.action == "worker":
            engine.worker(threading.Event())
            return
        if args.action == "tick":
            print(json.dumps({"executed": engine.tick()}))
            return
        if args.action not in ("history", "list"):
            engine.control(args.name, args.action)
        print(json.dumps(engine.view(args.name), indent=2))
    except KeyboardInterrupt:
        return
    except (OSError, ValueError, sqlite3.Error):
        parser.error("Check the workspace, schedule name and status.")
