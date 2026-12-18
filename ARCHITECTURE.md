# SALT runtime architecture

The v0.6 source package lives in src/salt_runtime. core.serial and
core.concurrent own the existing execution loops. core.operations defines a
read-only registry of transform and output-size functions and the unchanged
v1 identity algorithm. shield.validation admits input through that registry.
compute.worker_tuning handles temporary calibration jobs. errors defines
shared exceptions. The five repository scripts delegate through _salt_compat.
The parent launches workers via an absolute path to its own package with
Python isolated mode and site initialization disabled. This avoids importing
a same-named module from a workload directory or a different installation.

The local Python runtime has two execution paths. Both read declarative v1 JSON
through shield.validation.load_job. SHA-256 of the sorted JSON representation of
the whole workload remains the job key. Extra metadata affects identity.
No network or service is needed.

| Entry point | Ownership | Persistent identity |
|---|---|---|
| salt.execute | One process computes in order and checkpoints a batch | results(job, idx) |
| salt_concurrent.orchestrate | Supervisor initializes state, optionally samples, starts subprocesses and observes progress | tasks(job, idx) |
| salt_concurrent.run_worker | Claims under a SQLite write transaction, computes outside the lock, commits fenced results | job, index, owner and token |
| worker_tuning.calibrate | Samples copies in temporary databases with separate counters | No durable profile |

A worker may run a lease renewal thread with its own connection. SQLite permits
a single writer. The supervisor never hands task data to a shell. A worker reads
inputs from the trusted local state database. Results leave through Python
return values or CLI JSON. One supervisor per job is the supported configuration.
The two paths do not share completion records.

## Decisions

- [Local modular architecture](docs/adr/0001-modular-monolith.md)
- [Execution guarantees](docs/adr/0002-execution-guarantees.md)
- [Claim limits](docs/adr/0003-atomic-retry-enforcement.md)

See [failure behavior](docs/RELIABILITY-GUARANTEES.md) and
[operating limits](docs/KNOWN-LIMITATIONS.md).

## Store v1

The core imports its original table definitions from store.schema.
Explicit Store initialization installs two SQLite triggers, so a result
and its outbox row participate in the same commit across processes.
Store owns migration, ordered event reads, acknowledgments and snapshots.
The trigger approach adds per-result writes, but keeps worker coordination
and checkpoint logic unchanged. See [Store](docs/STORE.md).
