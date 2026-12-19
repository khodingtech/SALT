# SALT Runtime 1.0.0

SALT runs deterministic uppercase and SHA-256 jobs on a trusted local computer.
Resume an interrupted job using its original input, engine and SQLite file.
Use Store for durable result events, Flow for dependency pipelines and the
Python SDK for embedding. Python 3.10 or later with SQLite is required.
The wheel has no third-party runtime dependencies.

## Offline install on Windows

Download the wheel and SHA256SUMS from the
[GitHub release](https://github.com/khodingtech/SALT/releases/tag/v1.0.0)
into the same directory. In PowerShell, run these commands there.

```powershell
$wheel = "khoding_salt_runtime-1.0.0-py3-none-any.whl"
$expected = (Get-Content -Raw .\SHA256SUMS).Trim().Split(" ")[0]
if ((Get-FileHash -Algorithm SHA256 $wheel).Hash -ne $expected) { throw "Wheel checksum mismatch" }
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --no-index --no-deps $wheel
.\.venv\Scripts\python.exe -c "from salt_runtime.sdk import Client; print(Client('hello.db').transform('uppercase', ['salt']))"
```

Run the final command twice. The first call on a fresh database produces
SALT and the next reports zero newly processed items. The checksum detects
file changes. Obtain both files through a trusted channel.

## Upgrade and recovery

Stop writers and keep a verified backup. The v0.9 SDK API, workload identity
and both Store formats are unchanged. Malformed checkpoint rows can now fail
with invalid_state. Keep the original database for diagnosis. See
[migration](MIGRATION.md), [SDK](SDK.md), [Store](STORE.md) and [Flow](FLOW.md).

The CLI and SDK default to a 30-second lease and 7.5-second heartbeat.
For the lower-level orchestrate API, set heartbeat_interval=7.5 explicitly
with lease_seconds=30. A busy writer can delay renewal. Short leases may
repeat work and exhaust the retry budget. Late results are rejected by
ownership, token and expiry checks. Deduplicate external deliveries by event ID.

In [Windows short-lease diagnostics](https://github.com/khodingtech/SALT/actions/runs/50465947759),
seven of 76 non-crash jobs replayed a batch. The
[default timing controls](https://github.com/khodingtech/SALT/actions/runs/50466371426)
recorded zero replays across 76 jobs. These are bounded observations on RC2,
whose runtime code is unchanged in 1.0.0. See [test instructions](../TESTING.md).

Use one supervisor per job, trusted local storage and idempotent consumers.
Flow resumes on relaunch. Multi-day unattended execution, physical power loss
and network filesystems remain unqualified. See [operating limits](KNOWN-LIMITATIONS.md)
and the [security boundary](../SECURITY.md).
