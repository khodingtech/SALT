# Candidate operating limits

| Setting | Limit |
|---|---|
| UTF-8 file | 16 MiB |
| Sum of item UTF-8 bytes | 12 MiB |
| Sum of expected result UTF-8 bytes | 32 MiB |
| Items and characters per item | 100,000 each |
| JSON nesting | 64 containers |
| JSON structure | 200,000 container openings plus separators outside strings |
| Fixed or adaptive batch ceiling | 100,000 |
| Worker count or auto cap | 1–32, default two manual or four auto |
| Replacement budget | 0–100 |
| Attempt ceiling | 1–9223372036854775807, default eight |
| Lease, idle, poll, heartbeat, simulated delay | Finite, at most 86,400 seconds |
| Serial latency target | Positive and at most 86,400,000 ms |

Delay may be zero. Other durations must be positive. Heartbeat must be shorter
than the lease. Avoid durations below platform timer resolution. The limits
are admission policies in trusted code. Workloads cannot override them.
Split oversized jobs explicitly, keeping a separate mapping of output indexes.

File bounds do not enforce a hard RAM quota. Decoding, uppercase expansion,
serialization, result lists, Python workers and SQLite can consume additional
memory. The 32-process ceiling is a safety limit, not a recommendation.
Use two workers on modest hardware. SQLite serializes writes and long waits
can outlast a lease. Calibration uses temporary local copies.

Store supports one opt-in migration from the legacy layout. There is no automatic storage repair, distributed
coordinator, remote authentication, external side-effect recovery or durable
dead-letter queue. It assumes trusted database contents. Detected malformed
leases are reported, not silently reset. Timers cannot repair an incorrect
system clock. No pricing, performance or uptime guarantee is implied.
