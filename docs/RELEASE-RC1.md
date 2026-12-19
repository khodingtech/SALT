# SALT 1.0.0rc1 qualification

Candidate for review against v0.9 at b514b97. No stable publication or tag.
Use the [test procedure](../TESTING.md) and [upgrade guide](MIGRATION.md).

## Audit findings

- The serial cache trusted indices and null results. Concurrent admission
  could reuse a mismatched input or operation, invalid attempt count, out-of-range
  index or a completed row without a result. Eight regression cases failed on
  v0.9. RC1 rejects these cases before resuming. All 190 tests passed locally.
- SQLite transactions couple results to Store events. Fenced worker commits
  reject stale claims. Computation may repeat, including when a lease expires
  under write contention. Delivery still requires idempotent consumers.
- File validation and in-process operations share the allowlist. The SDK uses
  existing checkpoints. Both Store layouts passed 60 combined SDK resume calls
  and a v0.9 read of new concurrent results. The v0.6 migration test verifies
  recovery from the retained backup. This does not cover every historical file.
- The local database remains trusted. Checkpoint checks do not authenticate
  data or verify the content of every result. Use one supervisor per job.
  Flow needs explicit relaunch. No guarantees for network shares, disk loss,
  power failure or unattended multi-day operation are established here.

## First Linux comparison

Python 3.12.14 and SQLite 3.53.1. Seven alternating rounds per case with
fresh databases, batch size 16, 128 items and CLI startup included. All
56 runs returned expected results. Crash runs required one restart and replay.

| Median seconds | v0.9 | RC1 |
|---|---:|---:|
| Fixed | 0.1542 | 0.1427 |
| Adaptive | 0.1528 | 0.1506 |
| Injected crash | 1.1171 | 1.1164 |
| Large input | 0.3795 | 0.4099 |

The large-input increase warrants repetition. These samples do not establish
a general speedup. Fresh runs exclude most of the saved-row validation cost.
Review Windows timings, repeated recovery, stress results and any unexplained
failures before deciding on promotion. Keep test evidence tied to its commit.
