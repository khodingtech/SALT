"""Legacy tables shared by both engines and the opt-in Store."""

RESULTS = "CREATE TABLE IF NOT EXISTS results (job TEXT, idx INTEGER, result TEXT, PRIMARY KEY(job, idx))"

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    job TEXT NOT NULL,
    idx INTEGER NOT NULL,
    input TEXT NOT NULL,
    operation TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    owner TEXT,
    token TEXT,
    lease_until REAL,
    result TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(job, idx)
);
CREATE INDEX IF NOT EXISTS tasks_claimable ON tasks(job, status, lease_until);
"""

VERSION = 1
BASE = (RESULTS, *[sql.strip() for sql in SCHEMA.split(";") if sql.strip()])

# One row is both the durable event and the outbox entry. Only the delivery
# marker changes. RAISE also protects against an outer INSERT OR IGNORE.
def _trigger(name, action, engine, condition=""):
    return f"""CREATE TRIGGER {name} AFTER {action} {condition}
    BEGIN
        INSERT INTO salt_events(event_id, execution_id, item_index)
        VALUES (lower(hex(randomblob(16))), '{engine}:' || NEW.job, NEW.idx);
        SELECT CASE WHEN changes() != 1 THEN RAISE(ABORT, 'event write failed') END;
    END"""


MIGRATIONS = {
    1: (*BASE,
        """CREATE TABLE salt_events (
            seq INTEGER PRIMARY KEY,
            event_id TEXT NOT NULL UNIQUE,
            execution_id TEXT NOT NULL,
            item_index INTEGER NOT NULL,
            kind TEXT NOT NULL DEFAULT 'result_committed',
            created_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            acknowledged_utc TEXT,
            UNIQUE(execution_id, item_index)
        )""",
        "CREATE INDEX salt_pending ON salt_events(seq) WHERE acknowledged_utc IS NULL",
        _trigger("salt_serial_commit", "INSERT ON results", "serial"),
        _trigger("salt_worker_commit", "UPDATE OF status ON tasks", "concurrent",
                 "WHEN NEW.status='done' AND OLD.status!='done'")),
}


# Separate fresh-file layout. Version 1 remains the default.
COMPACT_VERSION = 2


def _compact_trigger(name, action, engine, condition=""):
    key = f"'{engine}:' || NEW.job"
    return f"""CREATE TRIGGER {name} AFTER {action} {condition}
    BEGIN
        INSERT INTO salt_executions(execution_id)
        SELECT {key} WHERE NOT EXISTS (
            SELECT 1 FROM salt_executions WHERE execution_id={key}
        );
        INSERT INTO salt_events(event_id, execution_key, item_index)
        SELECT lower(hex(randomblob(16))), execution_key, NEW.idx
        FROM salt_executions WHERE execution_id={key};
        SELECT CASE WHEN changes() != 1 THEN RAISE(ABORT, 'event write failed') END;
    END"""


COMPACT = (*BASE,
    """CREATE TABLE salt_executions (
        execution_key INTEGER PRIMARY KEY,
        execution_id TEXT NOT NULL UNIQUE
    )""",
    """CREATE TABLE salt_events (
        seq INTEGER PRIMARY KEY,
        event_id TEXT NOT NULL UNIQUE,
        execution_key INTEGER NOT NULL REFERENCES salt_executions(execution_key),
        item_index INTEGER NOT NULL,
        created_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        acknowledged_utc TEXT,
        UNIQUE(execution_key, item_index)
    )""",
    "CREATE INDEX salt_pending ON salt_events(seq) WHERE acknowledged_utc IS NULL",
    _compact_trigger("salt_serial_commit", "INSERT ON results", "serial"),
    _compact_trigger("salt_worker_commit", "UPDATE OF status ON tasks", "concurrent",
                     "WHEN NEW.status='done' AND OLD.status!='done'"))
