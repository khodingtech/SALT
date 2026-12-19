# SALT Studio 1.1.0

Studio runs on the same computer as your browser. Use Python 3.10 or later
with SQLite. No web framework, external fonts or network connection is required.

## Start on Windows

Double-click **Start-Studio.cmd** in the Studio checkout. It opens your default
browser with the examples folder and studio.db. Keep the terminal open.
For a custom folder run the following from PowerShell in the checkout.

```powershell
python salt_studio.py --folder examples --db studio.db --open
```

After [installing the preview wheel](../TESTING.md), the equivalent command is

```powershell
.\.venv\Scripts\salt-studio.exe --folder examples --db studio.db --open
```

On Linux use `python3 salt_studio.py --folder examples --db studio.db --open`.
Omit --open to print the private link without opening a browser. Use Ctrl+C
in the terminal to shut down. Closing a browser tab leaves the server running.

## Run and recover

1. Select hello.slt and choose **Run workload**. Check Results for ACORNHOEK,
   KHODING TECHNOLOGIES and SALT. Repeat the run to see zero new tasks.
2. Select hello.flow.json and choose **Run workflow**. Workflow shows the
   two independent steps and their dependent hash step in execution waves.
3. Choose Workers for active claim owners and completed worker reports.
   A fast job may finish between polls. A claim is a lease, not a process
   liveness check. Flow uses threads and reports progress by wave.
4. For longer runs, **Stop run** ends supervision or requests cancellation
   between Flow items. A finishing run may complete first. Uncommitted work
   can repeat. Select **Resume** with the unchanged definition and database.
   Previous claims may need up to 30 seconds to expire. Attempts still count
   toward the runtime retry limit.
5. After restarting Studio, select the same file and run it again to reuse
   committed checkpoints. Activity and the current results view are session
   data. The interface shows 20 output items per page.

Studio lists .slt and .flow.json files directly inside the selected directory.
It runs one job at a time with 1–8 workers or parallel steps. File contents
are copied at launch. A changed definition can start a different job.
See [local access precautions](../SECURITY.md).

[Desktop screenshot](studio-desktop.png) · [Narrow-screen workflow](studio-mobile.png)

## Create a workload

Choose **+ New** for a starter definition or **Edit copy** for an existing
file. Save with a new name such as labels.slt or digest.flow.json. Use letters,
digits, hyphens or underscores before the extension. Studio validates the JSON
and workload or dependency graph before creating the file. It never replaces
an existing definition. The editor accepts up to 256 KiB. Use an external
editor for larger workloads. The selected folder must be writable on a
filesystem supporting hard links.

## Compare runs

**Benchmark** runs the selection three times with the chosen settings.
Each trial uses its own empty temporary SQLite database. Timings include
execution, worker startup and database creation. They exclude the initial
file snapshot and comparison between trials. All three ordered outputs
must match. The monitor shows the trial number, then the median time.
The live database is never used for benchmark results. A stopped benchmark
starts over on the next benchmark request.

**History** shows the latest 100 finished, failed or stopped attempts.
Filter by workload or benchmark to inspect settings, output counts and
individual trial times. Summaries live beside the database in
`<database>.studio.json`. They omit input and result values. Activity and
result pages remain session-only. Abrupt process termination may leave no
summary for the interrupted run. Use one Studio instance per database.

## Back up and restore

Stop other writers and wait until Studio is idle. **Backups → Create backup**
makes a verified SQLite copy under `<database>.backups`. The UTC filenames
include a random suffix. **Restore copy** checks a selected snapshot and
writes a new restored-*.db beside the original. The active database stays
unchanged. Backups exclude workload files and Studio history. Keep the
unchanged definitions and separately protect copies off the original drive.

To use a restored file, stop Studio, then run this in PowerShell from the
checkout, substituting the filename Studio displayed.

```powershell
python salt_studio.py --folder examples --db ".\restored-YYYYMMDD-HHMMSS-xxxxxxxxxxxx.db" --open
```

[Run history](studio-history.png) · [Editor](studio-editor.png)

## Monitoring and recovery

![Studio showing the sample workflow in dark mode](studio-workflow.png)

Host usage samples system-wide CPU and physical RAM on Linux and Windows.
CPU needs two readings. A dash means unavailable. Linux uses the host
counters visible through /proc, which can exceed a container quota.
Theme follows the browser preference until changed. The browser remembers
the selection for the same address and port when local storage is available.

Workflow arrows connect declared dependencies. Scroll to see wide graphs.
The table lists full step names and progress. History charts show the last
20 completed attempts per mode, oldest first. Hover for filename and time.
Run durations include startup and checkpoint reuse. Benchmark bars show
the median of three fresh trials. Compare like workloads and settings.

For stopped or failed validated runs recorded by Studio 1.1.0 or its dev2 preview, choose **Retry
unfinished** in History. Studio checks the saved SHA-256 of the source
bytes, then uses the original worker and batch settings with the current
database. Completed work is reused where checkpoints exist. Missing
checkpoints mean work runs again. Existing leases and attempt limits apply.
Retries operate on the whole unfinished set. Benchmarks are excluded.
