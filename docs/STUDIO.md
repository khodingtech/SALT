# SALT Studio 1.1 preview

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
The preview has no file editor, arbitrary task retry, benchmark manager or
backup controls. Use the existing Store API for verified snapshots.
See [local access precautions](../SECURITY.md).

[Desktop screenshot](studio-desktop.png) · [Narrow-screen workflow](studio-mobile.png)
