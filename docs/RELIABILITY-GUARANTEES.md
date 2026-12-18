# v0.5.5 execution contract

These statements apply to one local SQLite database, trusted runtime and
storage, supported deterministic operations and a single supervisor per job.

* The serial path inserts at most one committed result per job/index. Fixed
  checkpoints can replay up to the full batch if interrupted before commit.
  Adaptive checkpoints cap the batch at max(1, max_replay), subject to the
  item limit. The zero setting commits every item. One computation may repeat.
* The concurrent path selects pending or expired tasks with attempts below
  the supplied ceiling while holding the SQLite write lock. An attempt counts
  from claim commit, even if computation never starts. Results require the
  same owner, token, claimed status and an unexpired lease at the transaction
  check. A current owner on its last attempt can still finish.
* A completed job returns historical results even under a lower ceiling.
  An exhausted unfinished task stops the run with retry_exhausted. Review
  the cause before deliberately raising the ceiling on the same database.
  Counters are never reset automatically.
* Heartbeats extend valid leases. They cannot demonstrate useful progress.
  The supervisor restarts its stall timer after additional committed results.
  The allowance is idle timeout plus lease duration, one configured batch
  of simulated work (capped at job size) and 30 seconds of startup/lock
  headroom. Idle peers wait without treating ordinary idle timeout as a crash.
  The restart count limits replacement processes independently.
* Lease timestamps use wall time. Progress uses a monotonic clock. During
  supervision an observed change over two seconds in their offset stops the
  run. Check system time, active workers and lease state before resuming.
  Clock changes between observations can still affect eligibility.
* Killing the supervisor does not guarantee its children have exited. Verify
  that all writers have stopped before recovery, backup or version changes.
  Process crash recovery assumes SQLite commits and the underlying storage
  remain intact. A successful claim, a computation and a durable result are
  distinct events. Computation may repeat or fail before starting.

A unique committed result is not a universal exactly-once execution guarantee.
External effects require idempotency keys, transactional outboxes where
appropriate and application reconciliation. The current operations have no
external effects.
