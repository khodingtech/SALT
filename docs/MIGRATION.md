# SALT migration

For the current services preview follow the [stopped-copy upgrade and rollback guide](RELIABILITY.md).
The historical procedures below apply to the older runtime releases only.

## v0.5.4 to v0.5.5 and rollback

No migration SQL or new database columns. Keep the existing normalized job
identity and entry point. Stop all writers, including orphaned subprocesses,
before changing versions. Use an independent backup location. From PowerShell,
substitute your real database path and a new backup name.

```powershell
python -c "import sqlite3; from pathlib import Path; p=Path('demo054.db').resolve(strict=True); b=Path('before055.db'); b.touch(exist_ok=False); s=sqlite3.connect(p.as_uri()+'?mode=ro',uri=True); d=sqlite3.connect(b); s.backup(d); print(d.execute('PRAGMA integrity_check').fetchone()); d.close(); s.close()"
```

Expect ('ok',). Verify application results on an expendable copy before
adopting the candidate. Install all sibling Python files together. Read
[limits](KNOWN-LIMITATIONS.md) for new input and option bounds. Ambiguous
JSON, duplicate keys and malformed Unicode items now fail early. The serial
adaptive batch cap and telemetry now include the in-flight transaction.
Concurrent limits count initial claims. No resetting of historical attempts.
Completed concurrent runs may have no worker samples. CLI runtime failures
return bounded errors on stderr. Successful results retain their payloads.

For invalid_state, stop writers, preserve a backup and check integrity, task
status, lease fields and local time. Do not hand-edit claims. If state cannot
be trusted, restore an independently verified snapshot into a separate path
or recompute the original supported deterministic workload on a fresh path.
Reconcile any state newer than the snapshot before replacing anything.

To roll back, stop all writers, back up current state, then use a separate
checkout of 20f65fb5aa038612124c7cfb880cf961fe8b7c90. Test reopening a copy.
Older code lacks atomic retry enforcement. Avoid mixing versions against
the same live database or replacing recent data with an older backup.

## v0.5.5 to v0.6 development builds

No database conversion or v1 identity change. Use an entire checkout or
install the wheel in a separate environment. Copying only the old five
scripts will no longer work. Prefer imports from salt_runtime for new
integrations. Legacy names remain checkout-only to avoid installing a
top-level salt module that could shadow other software. Restart workers
before changing versions. For rollback use revision 3466661 in a separate
directory with a verified database copy, following the backup steps above.

## v0.6 to v0.7 Store

Read [the Store guide](STORE.md) first. Stop all writers. Keep the legacy
database and start with a separate SQLite backup. Opening that copy with
Store upgrades its schema and leaves an additional verified pre-upgrade
snapshot in the same directory. The new execution_id report field does
not change task keys. For rollback restore the pre-upgrade snapshot into
a new path, check integrity and reconcile all subsequent results and
delivery acknowledgments before returning to v0.6 at 72d516c. The old
snapshot cannot include changes made after migration.

## v0.9 to 1.0.0

Stop writers and retain a verified snapshot before upgrading. For a plain
database, keep an offline SQLite backup. Install 1.0.0 in a separate
environment. Reuse the same job, engine and database. The SDK API version,
job identities and Store layouts are unchanged. Opening a legacy database
through Store still opts into migration. See [Store](STORE.md).

If resume returns invalid_state, preserve the original database. Check the
job and database paths, then restore a known-good backup to a new path or
recompute in a fresh file. Never repair an index by guessing. To roll back,
stop writers and switch to the prior environment with its retained snapshot.
Reconcile any external deliveries after the snapshot before restarting.
