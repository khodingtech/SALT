"""Durable local deliveries. Paths, queries and remote URLs belong to trusted host code."""
from contextlib import closing
import hashlib
import http.client
from itertools import chain, islice
import json
from pathlib import Path
import re
import sqlite3
from urllib.parse import urlsplit

from .automate import _child, _inputs, _json, LIMIT
from .sources import _authorize
from .storage import ConflictError
from .tabular import records, table
from ..shield.validation import integer

KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}")
SUFFIXES = (".csv", ".xlsx", ".json")
MAX_PENDING = 64


class InboxFull(ValueError):
    pass


def register(db, name, inputs):
    # Additive tables leave existing timer and file schedules unchanged.
    db.execute("""CREATE TABLE IF NOT EXISTS inboxes(
               name TEXT PRIMARY KEY, defaults TEXT, warning TEXT)""")
    db.execute("""CREATE TABLE IF NOT EXISTS deliveries(
               id INTEGER PRIMARY KEY, name TEXT, key TEXT, digest TEXT,
               inputs TEXT, run TEXT, status TEXT DEFAULT 'queued', error TEXT,
               preview TEXT, UNIQUE(name,key))""")
    db.execute("""CREATE INDEX IF NOT EXISTS pending_delivery ON deliveries(name,id)
               WHERE inputs IS NOT NULL""")
    defaults = {k: v for k, v in inputs.items() if k not in ("records", "csv")}
    db.execute("INSERT INTO inboxes(name,defaults) VALUES(?,?)", (name, _json(defaults)))


def _name(db, name):
    if type(name) is not str or not db.execute(
            "SELECT 1 FROM schedules WHERE name=? COLLATE BINARY AND seconds=0", (name,)).fetchone():
        raise ValueError("Select a connector inbox.")
    return name


def _receipt(row):
    return {k: row[k] for k in ("key", "status", "error", "preview")}


def summary(db, name):
    channel = db.execute("SELECT warning FROM inboxes WHERE name=?", (name,)).fetchone()
    pending = db.execute("SELECT count(*) FROM deliveries WHERE name=? AND inputs IS NOT NULL",
                         (name,)).fetchone()[0]
    recent = db.execute("""SELECT key,status,error FROM deliveries WHERE name=?
                         ORDER BY id DESC LIMIT 10""", (name,))
    return dict(waiting=pending, warning=channel[0], recent=[dict(r) for r in recent])


def claim(db, job):
    row = db.execute("""SELECT id,inputs FROM deliveries WHERE name=? AND inputs IS NOT NULL
                      ORDER BY id LIMIT 1""", (job["name"],)).fetchone()
    if row is None:
        return False
    job["inputs"] = row["inputs"]
    db.execute("UPDATE deliveries SET run=?,status='running',error=NULL WHERE id=?",
               (job["run"], row["id"]))
    return True


def finish(db, job, status, error=None, preview=None):
    if job["seconds"] != 0:
        return
    db.execute("""UPDATE deliveries SET status=?,error=?,preview=?,
               inputs=CASE WHEN ? IN ('done','skipped') THEN NULL ELSE inputs END
               WHERE name=? AND run=?""",
               (status, error, preview, status, job["name"], job["run"]))
    # Keep the receipt and fingerprint for deduplication. Bound stored output.
    if preview is not None:
        db.execute("""UPDATE deliveries SET preview=NULL WHERE name=? AND preview IS NOT NULL
                   AND id NOT IN (SELECT id FROM deliveries WHERE name=? AND preview IS NOT NULL
                                  ORDER BY id DESC LIMIT 100)""", (job["name"], job["name"]))


class Connectors:
    def __init__(self, engine):
        self.engine = engine
        # One bounded directory snapshot per active inbox, never file contents.
        self._seen = {}

    def folder(self, name):
        if type(name) is not str or not KEY.fullmatch(name):
            raise ValueError("Invalid inbox name.")
        return _child(self.engine.root, name + ".inbox")

    def receipt(self, name, key):
        with self.engine._db() as db:
            row = db.execute("SELECT * FROM deliveries WHERE name=? AND key=?",
                             (_name(db, name), key)).fetchone()
            if row is None:
                raise KeyError("Unknown delivery.")
            return _receipt(row)

    def submit(self, name, key, inputs):
        """Queue a complete workflow input object with an idempotency key."""
        if type(key) is not str or not KEY.fullmatch(key):
            raise ValueError("Use a delivery ID of 1 to 96 letters, digits, dots, hyphens or underscores.")
        return self._queue(name, "api." + key, inputs)

    def _queue(self, name, key, inputs, *, tabular=False):
        if type(inputs) is not dict:
            raise ValueError("Send a workflow input object.")
        with self.engine._db(True) as db:
            _name(db, name)
            if tabular:
                defaults = db.execute("SELECT defaults FROM inboxes WHERE name=?", (name,)).fetchone()
                inputs = {**json.loads(defaults[0]), **inputs}
            raw = _inputs(_json(inputs).encode())
            digest = hashlib.sha256(json.dumps(json.loads(raw), sort_keys=True).encode()).hexdigest()
            old = db.execute("SELECT * FROM deliveries WHERE name=? AND key=?", (name, key)).fetchone()
            if old:
                if old["digest"] != digest:
                    raise ConflictError("This delivery ID is already in use for different data.")
                return dict(created=False, **_receipt(old))
            if db.execute("SELECT count(*) FROM deliveries WHERE name=? AND inputs IS NOT NULL",
                          (name,)).fetchone()[0] >= MAX_PENDING:
                raise InboxFull("Inbox full. Finish pending work before sending more.")
            db.execute("INSERT INTO deliveries(name,key,digest,inputs) VALUES(?,?,?,?)",
                       (name, key, digest, raw))
            return dict(created=True, key=key, status="queued", error=None, preview=None)

    def upload(self, name, filename, raw):
        """Accept bytes only. A filename is a delivery identity, never an upload path."""
        if (type(filename) is not str or len(filename) > 120 or not filename.strip()
                or any(c in filename for c in "/\\:") or not filename.isprintable()):
            raise ValueError("Choose a short filename without a path.")
        suffix = Path(filename).suffix.lower()
        key = "file." + filename
        if suffix == ".json":
            return self._queue(name, key, json.loads(_inputs(raw)))
        return self._queue(name, key, {"records": table(raw, suffix)}, tabular=True)

    def scan(self, name):
        """Leave original files in place. Every delivery needs a fresh filename."""
        warning = None
        try:
            folder = self.folder(name)
            paths = list(islice(folder.iterdir(), 101))
            if len(paths) > 100:
                warning = "Archive processed files. Keep at most 100 entries in this inbox."
            else:
                with self.engine._db() as db:
                    known = {p.name for p in paths if db.execute(
                        "SELECT 1 FROM deliveries WHERE name=? AND key=?", (name, "file."+p.name)).fetchone()}
                previous = self._seen.get(name, {})
                current = {}
                queued = False
                for path in sorted(paths):
                    if path.name not in known and queued:
                        continue
                    if (path.name.startswith((".", "~"))
                            or path.suffix.lower() not in SUFFIXES):
                        continue
                    try:
                        if not _child(folder, path.name).is_file():
                            raise ValueError
                        stat = path.stat()
                        stamp = (stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
                        cached = previous.get(path.name)
                        if path.name in known and cached and cached[0] == stamp:
                            current[path.name] = cached
                            if cached[1]:
                                warning = cached[1]
                            continue
                        with path.open("rb") as stream:
                            raw = stream.read(LIMIT + 1)
                        # Compare canonical workflow inputs against durable receipts,
                        # including after a restart or an earlier manual upload.
                        receipt = self.upload(name, path.name, raw)
                        queued = queued or receipt["created"]
                        current[path.name] = (stamp, None)
                    except ConflictError:
                        warning = ("Changed file " + ascii(path.name)[:140] +
                                   " was not imported. Use a new filename for a new delivery.")
                        current[path.name] = (stamp, warning)
                    except InboxFull:
                        warning = "Waiting for space in this inbox."
                        break
                    except (ValueError, OSError, RecursionError):
                        warning = "Check format, size and permissions of " + ascii(path.name)[:140]
                self._seen[name] = current
        except (OSError, ValueError):
            warning = "Check the inbox directory and permissions."
        with self.engine._db(True) as db:
            db.execute("UPDATE inboxes SET warning=? WHERE name=? AND warning IS NOT ?",
                       (warning, name, warning))

    def from_sqlite(self, name, key, path, query, params=()):
        """Run a bounded read-only SELECT against a trusted local database."""
        source = Path(path).resolve(strict=True)
        if not source.is_file() or type(query) is not str or not 1 <= len(query.encode()) <= 16384:
            raise ValueError("Choose a SQLite file and a SELECT query.")
        with closing(sqlite3.connect(source.as_uri()+"?mode=ro", uri=True, timeout=2)) as db:
            db.execute("PRAGMA query_only=ON")
            db.execute("PRAGMA trusted_schema=OFF")
            db.set_authorizer(_authorize)
            budget = iter(range(5000))
            db.set_progress_handler(lambda: int(next(budget, None) is None), 1000)
            cursor = db.execute(query, params)
            names = [c[0] for c in cursor.description or ()]
            data = records(chain([names], cursor))
        if type(key) is not str or not KEY.fullmatch(key):
            raise ValueError("Choose a valid delivery ID.")
        return self._queue(name, "sql."+key, {"records": data}, tabular=True)

    def from_api(self, name, key, url):
        """Fetch one JSON object. Only host code supplies URLs. Never follow redirects."""
        parsed = urlsplit(url)
        if (not parsed.hostname or parsed.username is not None or parsed.fragment
                or not (parsed.scheme == "https" or
                        (parsed.scheme == "http" and parsed.hostname in ("127.0.0.1", "::1")))):
            raise ValueError("Use HTTPS or loopback HTTP without credentials or fragments.")
        client = http.client.HTTPSConnection if parsed.scheme == "https" else http.client.HTTPConnection
        conn = client(parsed.hostname, parsed.port, timeout=5)
        try:
            path = (parsed.path or "/") + ("?" + parsed.query if parsed.query else "")
            conn.request("GET", path, headers={"Accept": "application/json"})
            with conn.getresponse() as reply:
                if reply.status != 200 or reply.headers.get_content_type() != "application/json":
                    raise ValueError("Expected a successful JSON response.")
                return self.submit(name, key, json.loads(_inputs(reply.read(LIMIT+1))))
        finally:
            conn.close()

    def route(self, registry, product, topic, name, *, limit=10):
        """Transfer ownership to a durable inbox before acknowledging source events."""
        integer("limit", limit, high=50)
        if not {"events.pending", "events.ack"} <= set(registry.permissions().get(product, [])):
            raise ValueError("Missing producer permissions.")
        if type(topic) is not str or not topic.strip():
            raise ValueError("Choose one source topic.")
        with self.engine._db() as db:
            _name(db, name)
        if registry._lookup(product)[0].folder.resolve() == self.engine._app(name).folder.resolve():
            raise ValueError("Select a different source product.")
        events = registry.call(product, "events.pending", topic=topic, limit=limit)
        created = 0
        for event in events:
            key = hashlib.sha256(_json([product, event["event_id"]]).encode()).hexdigest()
            receipt = self._queue(name, "event."+key, event["payload"])
            created += int(receipt["created"])
            if not registry.call(product, "events.ack", event_id=event["event_id"]):
                raise ConflictError("Another consumer acknowledged this event.")
        return dict(accepted=len(events), created=created)
