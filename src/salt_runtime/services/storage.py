"""Private local app data, separate from SALT execution databases."""
from contextlib import closing, contextmanager
import json
import math
import sqlite3

from ..shield.validation import integer
from ..store.journal import full_sync

MAX_BYTES = 65536
MAX_SAFE = 2**53 - 1
APP_ID = 0x534C5441
DDL = (
    "CREATE TABLE state (key TEXT PRIMARY KEY, value TEXT NOT NULL, version INTEGER NOT NULL)",
    """CREATE TABLE events (
        sequence INTEGER PRIMARY KEY, event_id TEXT UNIQUE NOT NULL, topic TEXT NOT NULL,
        payload TEXT NOT NULL, acknowledged INTEGER NOT NULL DEFAULT 0
    )""",
    "CREATE INDEX pending_events ON events(sequence) WHERE acknowledged = 0",
    "CREATE INDEX recent_events ON events(topic, sequence)",
    "CREATE INDEX topic_pending ON events(topic, sequence) WHERE acknowledged = 0",
)


class ConflictError(ValueError):
    """Stale state revision or reuse of an event ID with different contents."""


def _name(value):
    if not isinstance(value, str) or not value.strip() or len(value.encode()) > 160:
        raise ValueError("Use a nonempty name of at most 160 UTF-8 bytes.")
    return value


def _normalize(value, depth, budget):
    # Bound nesting, expanded shared containers, and large scalar values before encoding.
    budget[0] -= 1
    if budget[0] < 0 or depth > 16:
        raise ValueError("Value exceeds structure limits.")
    if type(value) is dict:
        result = {}
        for key, item in value.items():
            if type(key) is not str:
                raise ValueError("JSON object keys must be strings.")
            _normalize(key, depth + 1, budget)
            result[key] = _normalize(item, depth + 1, budget)
        return result
    elif type(value) is list:
        return [_normalize(item, depth + 1, budget) for item in value]
    elif type(value) is str:
        budget[0] -= len(value.encode())
        if budget[0] < 0:
            raise ValueError("Value exceeds byte limit.")
    elif type(value) is int:
        integer("value", value, low=-MAX_SAFE, high=MAX_SAFE)
    elif type(value) is float:
        if not math.isfinite(value) or abs(value) > MAX_SAFE:
            raise ValueError("Use a finite, interoperable JSON number.")
        # Node serializes 1.0 as 1. Both must share an event identity.
        if value.is_integer():
            return int(value)
    elif value is not None and type(value) is not bool:
        raise ValueError("Use JSON-compatible data.")
    return value


def _encode(value):
    value = _normalize(value, 0, [MAX_BYTES])
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    if len(raw.encode()) > MAX_BYTES:
        raise ValueError("Maximum encoded value is 64 KiB.")
    return raw


@contextmanager
def _session(path, *, write=False, application=APP_ID, schema=DDL):
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=5)) as conn:
        conn.row_factory = sqlite3.Row
        full_sync(conn)
        with conn:
            # Serialize initialization, including two processes opening a new directory.
            conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            app = conn.execute("PRAGMA application_id").fetchone()[0]
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if (app, version) == (0, 0):
                if not write:
                    conn.rollback()
                    conn.execute("BEGIN IMMEDIATE")
                    app = conn.execute("PRAGMA application_id").fetchone()[0]
                    version = conn.execute("PRAGMA user_version").fetchone()[0]
                if (app, version) == (0, 0):
                    if conn.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone():
                        raise sqlite3.DatabaseError("Unrelated database.")
                    for statement in schema:
                        conn.execute(statement)
                    conn.execute(f"PRAGMA application_id={application}")
                    conn.execute("PRAGMA user_version=1")
                    app, version = application, 1
            if (app, version) != (application, 1):
                raise sqlite3.DatabaseError("Unrecognized SALT application database.")
            yield conn


class State:
    """Small JSON documents with optional optimistic concurrency control."""

    def __init__(self, path):
        self._path = path

    def get(self, key):
        """Return None for an absent key, or a value and version together."""
        _name(key)
        with _session(self._path) as db:
            row = db.execute("SELECT value,version FROM state WHERE key=?", (key,)).fetchone()
            if row is not None:
                return {"value": json.loads(row["value"]), "version": row["version"]}

    def put(self, key, value, *, expected_version=None):
        """Pass 0 for create-only or a previously read version to prevent lost updates."""
        values = self._prepare(key, value, expected_version=expected_version)
        with _session(self._path, write=True) as db:
            return self._write(db, *values)

    @staticmethod
    def _prepare(key, value, *, expected_version=None):
        _name(key)
        if expected_version is not None:
            integer("expected_version", expected_version, low=0, high=MAX_SAFE)
        return key, _encode(value), expected_version

    @staticmethod
    def _write(db, key, encoded, expected_version):
        old = db.execute("SELECT version FROM state WHERE key=?", (key,)).fetchone()
        version = old[0] if old else 0
        if expected_version is not None and expected_version != version:
            raise ConflictError("State changed. Read it again before updating.")
        db.execute("INSERT OR REPLACE INTO state VALUES(?,?,?)", (key, encoded, version + 1))
        return {"version": version + 1}


def _event(row):
    return dict(sequence=row["sequence"], event_id=row["event_id"], topic=row["topic"],
                payload=json.loads(row["payload"]), acknowledged=bool(row["acknowledged"]))


class Events:
    """A durable single-consumer outbox. Acknowledgements are shared by all readers."""

    def __init__(self, path):
        self._path = path

    def publish(self, topic, event_id, payload):
        """Reuse the same ID and payload on retry, including after acknowledgement."""
        return self.publish_many([dict(topic=topic, event_id=event_id, payload=payload)])[0]

    def publish_many(self, events):
        """Validate up front and commit one bounded batch, including retries, atomically."""
        if not isinstance(events, list) or not 1 <= len(events) <= 1000:
            raise ValueError("Supply 1 to 1,000 events.")
        rows = []
        size = 0
        for event in events:
            if type(event) is not dict or set(event) != {"topic", "event_id", "payload"}:
                raise ValueError("Expected topic, event_id and payload.")
            encoded = _encode(event["payload"])
            size += len(encoded.encode())
            if size > 4 * 1024**2:
                raise ValueError("Combined payloads exceed 4 MiB.")
            rows.append((_name(event["event_id"]), _name(event["topic"]), encoded))
        receipts = []
        with _session(self._path, write=True) as db:
            for event_id, topic, encoded in rows:
                old = db.execute("SELECT * FROM events WHERE event_id=?", (event_id,)).fetchone()
                if old is not None:
                    if old["topic"] != topic or old["payload"] != encoded:
                        raise ConflictError("This ID belongs to a different event.")
                    receipts.append(dict(sequence=old["sequence"], created=False))
                else:
                    cursor = db.execute("INSERT INTO events(event_id,topic,payload) VALUES(?,?,?)",
                                        (event_id, topic, encoded))
                    receipts.append(dict(sequence=cursor.lastrowid, created=True))
        return receipts

    def pending(self, *, topic=None, limit=10):
        """Read a bounded batch without reserving or removing anything."""
        integer("limit", limit, high=50)
        query = "SELECT * FROM events WHERE acknowledged=0"
        args = []
        if topic is not None:
            query += " AND topic=?"
            args.append(_name(topic))
        with _session(self._path) as db:
            return [_event(row) for row in db.execute(
                query + " ORDER BY sequence LIMIT ?", (*args, limit))]

    def latest(self, topic):
        _name(topic)
        with _session(self._path) as db:
            row = db.execute("SELECT * FROM events WHERE topic=? ORDER BY sequence DESC LIMIT 1",
                             (topic,)).fetchone()
            return _event(row) if row else None

    def _preview_pending(self, topic, limit):
        """Read only a capped count. Never initialise the source or decode payloads."""
        try:
            self._path.lstat()
        except FileNotFoundError:
            return 0
        if self._path.is_symlink() or not self._path.is_file():
            raise sqlite3.DatabaseError("Invalid source database.")
        uri = self._path.as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=1)) as db:
            db.execute("BEGIN")
            if (db.execute("PRAGMA application_id").fetchone()[0] != APP_ID or
                    db.execute("PRAGMA user_version").fetchone()[0] != 1):
                raise sqlite3.DatabaseError("Unrecognized SALT application database.")
            return db.execute("SELECT count(*) FROM (SELECT 1 FROM events "
                              "WHERE acknowledged=0 AND topic=? ORDER BY sequence LIMIT ?)",
                              (topic, limit)).fetchone()[0]

    def _ack_many(self, event_ids):
        """Commit one relay batch together. Already acknowledged IDs count as zero."""
        if not 1 <= len(event_ids) <= 50:
            raise ValueError("Supply 1 to 50 event IDs.")
        ids = [_name(value) for value in event_ids]
        marks = ",".join("?" for _ in ids)
        with _session(self._path, write=True) as db:
            updated = db.execute("UPDATE events SET acknowledged=1 "
                                 f"WHERE acknowledged=0 AND event_id IN ({marks})", ids)
            return updated.rowcount

    def ack(self, event_id):
        """Return True only for the first acknowledgement of an existing event."""
        return self._ack_many([event_id]) == 1
