# Reliability benchmark protocol

Run benchmark_reliability.py from the candidate checkout. Supply --baseline
with the path to salt_concurrent.py in a trusted v0.5.4 checkout. The reference
commit is 20f65fb5aa038612124c7cfb880cf961fe8b7c90. See [PowerShell steps](../TESTING.md).

Each round runs both versions in alternating order on identical SHA-256 inputs
with fresh databases. The fixed case uses two workers. Adaptive uses balanced
scheduling, automatic workers and adaptive batches. Crash forces the first of
one worker to exit after a claim with a one-second lease and 20 ms polling.
It caps job size at 32. Large uses 128 inputs of about 96,000 characters each.
The default batch size or adaptive ceiling is 16. Keep the machine plugged in
and record background activity, Python, SQLite and storage location.

- Wall time includes process launch, validation, scheduling, database work,
  subprocess exit and output generation. It excludes synthetic input generation
  and external result verification. Crash time is total recovery-run time,
  not an isolated measurement of the instant of failure to reclamation.
- Each successful output is checked in original order against independently
  computed hashes. The crash case also requires one restart and a replay.
  Failed rows remain in the JSON and cause nonzero exit. Ranges and medians
  use passing rows. Compare like configurations only.
- Database bytes measure the final SQLite file. Retry fraction counts indexes
  attempted more than once. Replay rate counts repeat claims over claims.
  SQLite acquisition timing covers successful worker BEGIN IMMEDIATE calls.
  It includes overhead, excludes heartbeats and can miss failed workers.
- If already available, psutil samples the runner and descendants at roughly
  10 ms intervals. Peak summed RSS can double-count shared pages or miss brief
  peaks. CPU is the sum of last observed process CPU times divided by wall
  time, expressed as percent of one core. Sampling can miss process exits.
  No hard memory guarantee follows from these observations.

Use --cases fixed --size 1000, then --size 10000 --batch-size 256 and
--size 100000 --batch-size 1024. Use at least five rounds. For a slowdown
above 10%, investigate and repeat before drawing conclusions. The primary
runner is compared at the CLI boundary. Existing controller, tuning and
scheduling scripts retain their original narrower measurements.
