# SALT 1.0.0rc2 review

RC2 retains the [RC1 integrity checks](RELEASE-RC1.md), database layouts
and SDK v1. It changes how already-admitted tasks and results are reused.

- A full serial resume returns the ordered results it has just checked.
  Partial resume reads the saved values before processing gaps, which may
  cost more for large stored strings. Only full resume avoids a second read.
- Concurrent admission verifies each saved row under the write lock. The
  (job, idx) primary key, integer range check and count establish coverage.
  If every task exists, admission skips redundant inserts. Pending tasks
  still run. Incomplete queues retain the existing insert path.
- Neither optimization verifies the semantic content of a stored text result.
  Use trusted local state and retain a backup before upgrading.

## Initial Linux measurement

Eight alternating CLI trials per case used 10,000 uppercase items, batch
size 256 and distinct databases initialized by RC1. Setup was excluded.
Times include startup, validation, opening the database and emitting JSON.
Every run checked ordered outputs and the number of new items.

| Median milliseconds | RC1 | RC2 |
|---|---:|---:|
| Full serial resume | 66.14 | 55.70 |
| Half complete serial job | 114.62 | 114.13 |
| Full concurrent resume | 90.08 | 78.27 |

These workload-specific observations do not establish a fresh-run speedup.
Compare other platforms separately. See [test commands](../TESTING.md).

## Endurance scope

Each cycle submits distinct jobs to two growing databases, validates ordered
results, consumes one page of events and checks the pending queue. Every fifth
cycle starts with a single worker to guarantee the injected crash happens after
a claim. A second worker could otherwise drain a short queue before injection.
Recovery cycles verify a snapshot, restore it to a new path and check resume
and acknowledgment persistence. Other cycles use two workers. The separate
Store stress benchmark covers live snapshots and delivery during execution.

The duration is a minimum and a cycle can finish after the deadline. These
are bounded process-failure exercises. Multi-day operation, power loss,
disk exhaustion and external consumer side effects remain unqualified.
