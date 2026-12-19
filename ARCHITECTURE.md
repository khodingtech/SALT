# SALT runtime architecture

The source package lives in src/salt_runtime. core.serial and
core.concurrent own the existing execution loops. core.operations defines a
read-only registry of transform and output-size functions and the unchanged
v1 identity algorithm. shield.validation admits input through that registry.
compute.worker_tuning handles temporary calibration jobs. errors defines
shared exceptions. The compatibility scripts delegate through _salt_compat.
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

## Store schemas 1 and 2

The core imports its original table definitions from store.schema.
Explicit Store initialization installs two SQLite triggers, so a result
and its outbox row participate in the same commit across processes.
Store owns migration, ordered event reads, acknowledgments and snapshots.
The trigger approach adds per-result writes, but keeps worker coordination
and checkpoint logic unchanged. See [Store](docs/STORE.md).

## Release candidate boundaries

The SDK delegates to the same serial, concurrent and Flow engines as the
checkout commands. Flow validates a dependency graph and schedules independent
steps in bounded thread pools. Each step uses serial checkpoints keyed by the
definition, step and resolved input. An interrupted invocation needs a restart.
The SDK and Flow introduce no additional service or background coordinator.

During resume, serial execution checks index bounds and text result types.
Concurrent initialization compares stored inputs and operations to the submitted
job under its admission lock. It also checks indices, attempt counts and result
types. This adds work proportional to saved state. It cannot detect a plausible
but incorrect text result. See [qualification](docs/RELEASE-RC1.md).

## Studio preview

The standard-library loopback server serves bundled HTML, CSS and JavaScript.
One Studio instance owns a single background execution and a short in-memory
activity history. It snapshots a selected local file, validates through the
SDK and delegates to the existing concurrent supervisor or Flow. Runtime
hooks accept a stop event. Flow reports wave boundaries. Studio reads claim
counts with a read-only SQLite connection. Committed progress lives in the
existing database. No browser-supplied database paths, shell commands,
runtime dependencies or schema changes are introduced.

Studio keeps up to 100 run summaries in a separate JSON file, replaced
atomically after each attempt. Workspace creates validated files without
overwriting existing definitions and uses Store's verified SQLite copy
operation for backups and new-path restores. Benchmarks use the same
execution path three times with fresh temporary databases and compare
ordered outputs. No runtime tables are added.
