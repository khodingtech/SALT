# SALT runtime architecture

The local Python runtime has two execution paths. Both read declarative v1 JSON
through salt_validation.load_job. SHA-256 of the sorted JSON representation of
the whole workload remains the job key. Extra metadata affects identity.
salt_errors defines public error categories. No network or service is needed.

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
