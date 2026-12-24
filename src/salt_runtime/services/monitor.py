"""Read-only local service diagnostics. Reports counts and resource use, never payloads."""
from contextlib import closing
from datetime import datetime, timezone
import shutil
import sqlite3

from . import storage, data, rag, cache

DATABASES = {"app": storage.APP_ID, "data": data.APP_ID, "knowledge": rag.APP_ID, "jobs": None}


def _metrics(db, name):
    def count(sql):
        return db.execute(sql).fetchone()[0]

    if name == "app":
        return dict(keys=count("SELECT count(*) FROM state"),
                    events=count("SELECT count(*) FROM events"),
                    pending=count("SELECT count(*) FROM events WHERE acknowledged=0"))
    if name == "data":
        usage = cache._stats(db)
        return dict(cache_entries=usage["entries"], cached_reports=usage["reports"],
                    cache_bytes=usage["payload_bytes"], datasets=count("SELECT count(*) FROM datasets"),
                    records=count("SELECT count(*) FROM records"),
                    unfinished=count("SELECT count(*) FROM imports WHERE processed<total"),
                    rejected=count("SELECT count(*) FROM issues"))
    if name == "knowledge":
        return dict(documents=count("SELECT count(*) FROM documents"),
                    chunks=count("SELECT count(*) FROM chunks"))
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if not tables.intersection({"results", "tasks"}):
        raise sqlite3.DatabaseError("Unknown runtime file")
    stats = {}
    if "results" in tables:
        stats["serial_results"] = count("SELECT count(idx) FROM results")
    if "tasks" in tables:
        stats["tasks"] = count("SELECT count(*) FROM tasks")
        stats["unfinished"] = count("SELECT count(*) FROM tasks WHERE status!='done'")
    return stats


def _inspect(folder, name, app_id, verify):
    path = folder / (name + ".db")
    try:
        if not path.exists():
            return {"status": "unused", "bytes": 0}
        if path.is_symlink() or not path.is_file() or not path.stat().st_size:
            return {"status": "unavailable"}
        with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True, timeout=.25)) as db:
            db.execute("PRAGMA query_only=ON")
            db.execute("BEGIN")
            if app_id is not None and (db.execute("PRAGMA application_id").fetchone()[0] != app_id
                                       or db.execute("PRAGMA user_version").fetchone()[0] != 1):
                return {"status": "unrecognized"}
            if verify and db.execute("PRAGMA quick_check(1)").fetchone() != ("ok",):
                return {"status": "check_failed"}
            return dict(status="ok", bytes=path.stat().st_size, **_metrics(db, name))
    except (OSError, sqlite3.Error):
        return {"status": "unavailable"}


class Monitor:
    def __init__(self, folder):
        self.folder = folder
        self._host = None

    def snapshot(self, *, verify=False, pending_limit=100):
        from ..shield.validation import integer
        if type(verify) is not bool:
            raise ValueError("verify must be boolean")
        integer("pending_limit", pending_limit)
        if self._host is None:
            from ..studio.resources import Monitor as Host
            self._host = Host()
        host = dict(self._host.read())
        alerts = []
        try:
            parent = self.folder
            while not parent.exists() and parent != parent.parent:
                parent = parent.parent
            disk = shutil.disk_usage(parent)
            host["free_bytes"] = disk.free
            if disk.free < 256 * 1024**2:
                alerts.append("disk_low")
        except OSError:
            host["free_bytes"] = None
        databases = {k: _inspect(self.folder, k, v, verify) for k, v in DATABASES.items()}
        for name, result in databases.items():
            if result["status"] not in ("ok", "unused"):
                alerts.append(name + "_unavailable")
        if databases["app"].get("pending", 0) >= pending_limit:
            alerts.append("event_backlog")
        if databases["data"].get("unfinished"):
            alerts.append("incomplete_imports")
        if databases["data"].get("rejected"):
            alerts.append("import_issues")
        if self.folder.exists() and not self.folder.is_dir():
            alerts.append("invalid_folder")
        status = "idle" if all(d["status"] == "unused" for d in databases.values()) else "ok"
        return dict(status="attention" if alerts else status, alerts=alerts, host=host,
                    checked_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    databases=databases, verification_requested=verify)
