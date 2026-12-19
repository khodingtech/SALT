# SALT Store (v0.7.2 development)

Store is a local SQLite API. Use a trusted database on a private filesystem.
Stop all writers before migrating. By default a new path starts at schema version 1.
For existing v0.6 files the constructor is an explicit migration request.

```python
from salt_runtime import orchestrate
from salt_runtime.store import Store

store = Store("retail-demo.db")
print(store.migration_backup, store.verify())
report = orchestrate("examples/hello.slt", store.path, workers=2)
for event in store.events(execution_id=report["execution_id"], pending=True):
    print(event["event_id"], event["item_index"])
    # Acknowledge only after your application has durably handled the event.
```

## Delivery semantics

- Execution IDs are serial: or concurrent: followed by the existing job hash.
  They identify one logical workload per engine across restarts, not an
  individual invocation or a unique database. Metadata changes the hash.
- A committed serial insert or fenced transition to done records one
  result_committed event per item in the same transaction. Existing results
  are not backfilled. Claims, failed attempts and empty jobs emit no event.
- Each event has a persistent random ID, item index, execution ID, local
  sequence, kind, creation time and optional acknowledgment. No input or
  result contents are copied. Page with after=last_seq and limit from 1 to
  1,000. Sequence order follows local commits, not input order or wall time.
- Use store.acknowledge(event_id) after durable consumption. It returns True
  once and False on repeats. Unknown IDs raise KeyError. Pending reads do
  not reserve events. Consumers must deduplicate deliveries by event ID.
  Restart from the earliest pending event after interruption. This single
  acknowledgment stream has no network transport or automatic dispatcher.

## Storage operations

Store checks schema definitions and PRAGMA user_version. It rejects unsupported
versions and unexpected user objects. The first upgrade takes a reserved
write lock, makes a verified backup using a separate reader and then applies
additive DDL and the new version in one transaction. On failure stop and
inspect the original and backup. SQLite exceptions, StoreError and OS failures
are surfaced to the caller. Ordinary legacy runners do not initialize or
validate Store schema. Use Store before starting them on managed state.

```python
snapshot = store.backup("snapshot-001.db")
restored_path = Store.restore(snapshot, "restored-001.db")
print(Store(restored_path).verify())
```

The snapshot and destination must be new names. Never restore over live
state. Restore preserves schema version, including version zero until
explicitly upgraded. Backup uses SQLite's backup API, verifies a staged file
and publishes via a no-overwrite hard link. Destinations need hard-link
support such as NTFS or ext4. Use private directories and leave space for
a full copy plus journal and event growth. Do not mix old writers with Store.
verify() checks SQLite integrity and expected schema, not the provenance
or business accuracy of records. Acknowledged rows are retained. Restoring
an old snapshot may repeat delivery or lose more recent results. Reconcile
before reconnecting consumers. No scheduled backups or retention service.

## Local measurement

Run python benchmark_store.py --size 1000 --rounds 5 from the source checkout.
Five alternating pairs per engine used fresh files, SHA-256, batches of 64
and two workers for concurrent runs. Medians include Store setup when enabled.
Backup and restore times are recorded separately. All 20 ordered outputs and
ten restored outboxes passed on Linux Python 3.12.14.

| Engine | Ordinary median | Store median | Ordinary DB bytes | Store DB bytes |
|---|---:|---:|---:|---:|
| Serial | 0.0417 s | 0.0439 s | 245760 | 585728 |
| Concurrent | 0.1627 s | 0.1662 s | 385024 | 724992 |

The storage increase includes the extra schema, events and indexes.
These small runs do not establish performance on Windows or sustained use.

## v0.7.1 performance options

After successful delivery, call `store.acknowledge_many(event_ids)` with up
to 1,000 IDs. One transaction marks the group and returns the number newly
acknowledged. Repeated IDs are harmless. An unknown ID raises KeyError and
rolls back the group. Acknowledgment retains event history. Consumers must
still tolerate redelivery if interrupted before the acknowledgment commits.

For a local disk on one machine, stop all other database clients before
calling `store.configure_journal("wal")`. Use SQLite 3.51.3 or newer on
every client. SALT checks this conservative minimum when enabling WAL due
to the [SQLite WAL reset bug](https://sqlite.org/wal.html#walreset).
WAL persists across opens. Avoid network shares and allow room for the
-wal and -shm files. Use Store snapshots for portable backups. To revert,
stop other clients and call `store.configure_journal("delete")`. SALT
keeps writer synchronization at FULL or stronger.

Five Linux rounds with SQLite 3.53.1 measured median times in milliseconds.

| Mode | v0.7 total | Candidate total | Candidate WAL total | 32 single acks | Group of 32, default |
|---|---:|---:|---:|---:|---:|
| Serial | 46.676 | 40.053 | 38.501 | 58.866 | 2.037 |
| Concurrent | 162.899 | 162.708 | 118.780 | 48.901 | 2.486 |

Acknowledgments are timed separately. Store added 332 KiB per fresh
1,000-task database in both engines across all Store profiles. The
uniqueness indexes remain in place. These observations are specific to
this host and workload. See [testing instructions](../TESTING.md).

## v0.7.2 compact databases

Use this option for a fresh database when many events share an execution ID.

```python
from salt_runtime.store import Store

store = Store("new-compact.db", compact=True)
assert store.verify() == 2
```

Schema 2 stores each execution ID once. Its events use integer references.
The events API returns the same fields, including the result_committed kind.
Reopen with Store(path). Verification checks for orphaned references.
Older Store releases cannot open this layout. Keep the default schema 1
for backward compatibility. Requesting compact mode on a v0.6 or schema 1
database raises StoreError without converting the file. There is no downgrade.

In seven Linux rounds of the [1,000-item comparison](../TESTING.md),
the median serial database shrank from 572 KiB on v0.7.1 to 412 KiB
and the concurrent database from 708 KiB to 540 KiB. Median setup plus
execution rose from 37.1 to 43.4 ms serial and 144.3 to 165.8 ms concurrent.
The extra lookup can cost time, and small workloads may see no savings.
