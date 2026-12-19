# SALT Studio v1.1.0

Studio brings local jobs and workflows into a browser on the same computer.
Monitor workers and host usage, inspect dependency diagrams, compare benchmark
medians, and retry unfinished work from History. Create verified SQLite
backups and restore to a separate file. The wheel requires Python 3.10 or
later with SQLite and has no third-party runtime dependencies.

## Install offline on Windows

Download the wheel and SHA256SUMS from the
[GitHub release](https://github.com/khodingtech/SALT/releases/tag/v1.1.0).
In PowerShell, open the folder containing both files and run this block.

```powershell
$wheel = "khoding_salt_runtime-1.1.0-py3-none-any.whl"
$expected = ((Get-Content .\SHA256SUMS -Raw) -split '\s+')[0]
if ((Get-FileHash $wheel -Algorithm SHA256).Hash -ne $expected) { throw "Checksum mismatch" }
python -m venv .venv-salt11
.\.venv-salt11\Scripts\python.exe -m pip install --no-index --no-deps $wheel
New-Item -ItemType Directory -Force workloads | Out-Null
.\.venv-salt11\Scripts\salt-studio.exe --folder workloads --db studio.db --open
```

Choose **+ New** to create a workload. With a source checkout, double-click
**Start-Studio.cmd** to use the examples instead. Keep the terminal open
and keep the local access link private.

## Upgrade from v1.0.0

Stop active writers and make a verified backup before opening an existing
database. The checkpoint format is unchanged. Start Studio with the same
workload folder and database to reuse matching checkpoints. History starts
with runs made through Studio. Retrying respects leases and attempt limits.
Keep the original environment and backup for rollback.

Use one Studio instance per database on a trusted local computer.
Backups exclude workload files and history. CPU and RAM readings cover
the host on Windows and Linux. Benchmark trials use temporary databases.

[Studio guide](https://github.com/khodingtech/SALT/blob/v1.1.0/docs/STUDIO.md)
