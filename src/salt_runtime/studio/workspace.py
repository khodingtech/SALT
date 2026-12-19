"""Studio-managed files. No request selects a database or directory."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import uuid

from ..sdk import validate
from ..store import Store

EDITOR_BYTES = 256 * 1024


class Workspace:
    def __init__(self, folder, database):
        self.folder = folder
        self.db = database
        self.history = database.with_name(database.name + ".studio.json")
        self.snapshots = database.with_name(database.name + ".backups")

    def save(self, name, text):
        if (not isinstance(name, str) or not isinstance(text, str)
                or not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}(?:\.slt|\.flow\.json)", name)
                or re.fullmatch(r"CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9]", name.split(".")[0], re.I)
                or self.folder / name == self.db):
            raise ValueError("invalid filename")
        raw = text.encode()
        if len(raw) > EDITOR_BYTES:
            raise ValueError("editor limit")
        with TemporaryDirectory(dir=self.folder) as tmp:
            file = Path(tmp) / "draft"
            file.write_bytes(raw)
            validate(file, workflow=name.endswith(".flow.json"))
            os.link(file, self.folder / name)

    def recent(self):
        if not self.history.exists():
            return []
        if self.history.is_symlink() or self.history.stat().st_size > 1024*1024:
            raise ValueError("history unavailable")
        entries = json.loads(self.history.read_text(encoding="utf-8"))
        if not isinstance(entries, list) or not all(isinstance(row, dict) for row in entries):
            raise ValueError("invalid history")
        return entries[:100]

    def remember(self, state, count):
        entry = {k: state[k] for k in ("attempt", "digest", "name", "status", "elapsed", "workers", "batch",
                 "error", "job_id", "flow_id", "kind", "samples", "median_ms", "benchmark")
                 if k in state}
        entry.update(count=count, time=datetime.now(timezone.utc).isoformat(timespec="seconds"))
        entries = [entry, *self.recent()[:99]]
        with TemporaryDirectory(dir=self.db.parent) as tmp:
            file = Path(tmp) / "history"
            file.write_text(json.dumps(entries), encoding="utf-8")
            os.replace(file, self.history)

    def backups(self):
        if self.snapshots.is_symlink() or self.snapshots.resolve().parent != self.db.parent:
            raise ValueError("invalid backup location")
        if not self.snapshots.exists():
            return []
        return sorted((p.name for p in self.snapshots.iterdir()
                       if re.fullmatch(r"\d{8}-\d{6}-[0-9a-f]{12}\.db", p.name)
                       and not p.is_symlink() and p.is_file()), reverse=True)

    def snapshot(self, source=None):
        names = self.backups()
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:12]
        if source is None:
            if not self.db.is_file():
                raise FileNotFoundError
            self.snapshots.mkdir(exist_ok=True)
            # Verified SQLite copy accepts legacy state without migrating the live file.
            return Store.restore(self.db, self.snapshots / (stamp+".db")).name
        if source not in names:
            raise ValueError("unknown backup")
        target = self.db.with_name("restored-"+stamp+".db")
        return Store.restore(self.snapshots / source, target).name
