# SALT testing

## v1.1 Studio source and installed package on PowerShell

Use the full SDK checkout. Run the 364 source tests, build the wheel
with setuptools 64+ and wheel already installed, then exercise it in a fresh
environment. Neither a checkout nor build tools are needed by wheel users.

```powershell
python -B -m unittest discover -s tests -v
python benchmark_store.py --size 1000 --rounds 5
python -m pip wheel . --no-index --no-deps --no-build-isolation -w dist
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --no-index --no-deps --find-links dist khoding-salt-runtime==1.1.0+services.12
.\.venv\Scripts\python.exe -I tools/check_install.py
.\.venv\Scripts\python.exe -I tools/check_sdk_install.py
.\.venv\Scripts\python.exe -I tools/check_studio_install.py
.\.venv\Scripts\python.exe -I tools/check_services_install.py --node
```

The last integration check uses Node 18+. Omit --node for a Python-only check.
Use a new environment for each build of the same development version.
The installation check exercises CLI commands, worker replacement and
resume from a temporary working directory. The older qualification counts
below describe the v0.5.5 checkout.

## Serial checkpoint smoke test

Requires Python 3.10+; no packages or paid services.

Run from the repository root:

```bash
python -m unittest discover -s tests -v
python salt.py examples/hello.slt --db demo.db --max-items 1
python salt.py examples/hello.slt --db demo.db
python salt.py examples/hello.slt --db demo.db
```

On Windows, use `py` instead of `python` if needed.

Expected: unit tests pass; first command processes 1 of 3 items; second reaches 3 of 3; third reports `newly_processed: 0`. This demonstrates checkpointing and idempotent results for supported deterministic operations. It does **not** demonstrate recovery of arbitrary side effects, distributed execution, or a novel scheduling algorithm.

A .slt file is JSON containing `version: 1`, an `operation` of `uppercase` or `sha256`, and a string `items` array. Never run untrusted executable code from workload files.

## Concurrent smoke test on Windows PowerShell

Open PowerShell at the root of the complete candidate checkout. Use Python 3.10 or newer.
Enter each command on one line. The run help should list --adaptive and --schedule.

```powershell
python salt_concurrent.py run --help
python salt_concurrent.py run examples/hello.slt --schedule balanced --adaptive --workers auto --max-workers 4 --db demo054.db
python -m unittest discover -s tests
```

Expect three completed items, adaptive set to true and schedule set to balanced.
Auto selects one worker for this small example. Repeating the same command
resumes the completed job with zero newly completed tasks.

## v0.5.5 local qualification

Run only from the candidate tree after it is available locally. Revision v0.5.4 lacks this benchmark and these tests. Use a fresh directory
for databases and a separate trusted baseline checkout. No PowerShell
execution-policy changes or third-party packages are needed.

```powershell
python --version
python -c "import platform,sqlite3,sys; print(platform.platform(),sys.executable,sqlite3.sqlite_version)"
python -B -m unittest discover -s tests -v
python salt_concurrent.py run examples/hello.slt --workers 2 --max-task-attempts 1 --db demo055.db
python salt_concurrent.py run examples/hello.slt --workers 2 --max-task-attempts 1 --db demo055.db
python benchmark_reliability.py --rounds 5 --cases fixed adaptive crash large --output windows055.json
```

Expect 114 passing tests. On a fresh database the first invocation returns
three new results. The second reports zero newly completed tasks. For the
benchmark check for zero failures in each case. The crash case should record
one restart and replayed claims. If the benchmark exits nonzero, retain its
JSON and inspect the failed rows. Missing optional psutil yields null memory
and CPU fields. Runtime operation and timing still work offline.

To compare against an existing local Git history, export the exact earlier
revision into a new temporary directory. Run from the candidate repository root.

```powershell
$base = Join-Path $env:TEMP ([guid]::NewGuid().ToString())
New-Item -ItemType Directory -Path $base
git archive --format=zip --output="$base.zip" 20f65fb5aa038612124c7cfb880cf961fe8b7c90
Expand-Archive -LiteralPath "$base.zip" -DestinationPath $base
python benchmark_reliability.py --baseline "$base\salt_concurrent.py" --rounds 5 --cases fixed adaptive crash large --output windows-comparison.json
```

Only use trusted source trees. The benchmark executes the supplied Python
runner. Keep benchmark JSON locally until reviewed.

## Store performance on PowerShell

From a checkout with the v0.7.1 Store commit available, run the following.
Only supply trusted code as the baseline because the benchmark executes it.

```powershell
$base = Join-Path $env:TEMP ([guid]::NewGuid().ToString())
New-Item -ItemType Directory -Path $base
git archive --format=zip -o "$base.zip" 0e64995d3ca0fb908e1a880d4b7ee14c3b64550f
Expand-Archive -Path "$base.zip" -DestinationPath $base
python benchmark_store_profile.py --baseline $base --rounds 5
```

Compare total_ms (setup plus execution) and ack32_ms separately. The latter
measures a group of 32 acknowledgments on both v0.7.1 and
the candidate. Each fresh database holds 1,000 SHA-256 tasks in batches
of 64. Concurrent execution uses two workers. WAL appears only on supported
SQLite builds. Closed file sizes exclude temporary journal and shared memory files.

## Store release checks on PowerShell

Run from the repository root on a local disk. The first command mirrors
Windows CI. The second extends the run with deliberate per-item delays.

```powershell
python -u benchmark_store_stress.py --size 10000 --delay 0.001
python -u benchmark_store_stress.py --size 30000 --delay 0.004
```

Each layout runs four workers with 128-item claims, a five-second lease,
heartbeats and one injected crash. A consumer acknowledges pages during
execution and takes a live snapshot. Both the original and restored database
must produce all expected hashes in order, one event per index, a complete
delivery set and no pending events. This checks one consumer with a saved
delivery set. External side effects still require idempotent consumers.

The serial comparison rotates plain, default and compact databases across
three rounds for each batch size. It reports median seconds for 4,096 hashes
including result reads and excluding Store setup, verification and delivery.
Batches of 64 and 256 require 64 and 16 checkpoints respectively. Larger
batches increase potential recomputation on interruption. No defaults change.
Treat a timing difference as workload-specific and repeat noisy comparisons.

## Flow checks

Follow the [PowerShell example](docs/FLOW.md) twice and verify all six checkpoints are reused.

## Release qualification on PowerShell

After the isolated wheel checks above, use a checkout with the two baseline
commits available. The following commands execute code from those commits.
Use trusted sources only. Allow several minutes for the stress run.

```powershell
$work = Join-Path $env:TEMP ([guid]::NewGuid().ToString())
New-Item -ItemType Directory -Path $work
git archive --format=zip -o "$work\previous.zip" b514b976e9d510dd774fda8517e1da91f766972c
Expand-Archive "$work\previous.zip" "$work\previous"
git archive --format=zip -o "$work\legacy.zip" 72d516cd2bd8d9654a22b3ec340d029e27962f0a
Expand-Archive "$work\legacy.zip" "$work\legacy"
.\.venv\Scripts\python.exe -I tools/check_release.py "$work\previous"
.\.venv\Scripts\python.exe -I tools/check_store_install.py "$work\legacy"
python benchmark_reliability.py --baseline "$work\previous\salt_concurrent.py" --rounds 7 --cases fixed adaptive crash large --output "$work\benchmark.json"
python -u benchmark_store_stress.py --size 10000 --delay 0.001
```

For the extended Linux workload use the same stress command with
`--size 100000 --delay 0.003`. Check each exit code and keep the JSON report.

## Release comparison and repeated recovery on PowerShell

Continue in the same PowerShell session with the temporary directory above.
Use a trusted checkout and run the commands from its root.

```powershell
git archive --format=zip -o "$work\rc1.zip" 0b795786ecda91a6c406bc458b5048980500781d
Expand-Archive "$work\rc1.zip" "$work\rc1"
python benchmark_resume.py --baseline "$work\rc1" --rounds 8 --size 10000
python -u benchmark_endurance.py --seconds 360 --size 1000
```

Windows CI runs six paired trials and a 90-second recovery exercise per
Python version. Use a local temporary directory with room for both databases
and snapshots. See [RC2 review](docs/RELEASE-RC2.md) for limits.

## Studio browser checks

Follow [Studio](docs/STUDIO.md) with a fresh database. Test both sample
files twice, inspect Workers and Workflow and verify the second run reuses
completed work. For interruption testing select a large workload and a
batch of one. Stop after progress begins, increase the batch size, then
resume. Confirm ordered results, including the second page. The automated
wheel check exercises HTTP assets, execution and resume without a browser.

For the Studio workspace checks, use **Edit copy** on hello.slt and save
under a fresh name. Run it, create a backup, then restore a separate copy.
Benchmark the same file. Verify that History lists all three trial times
and the median after restarting Studio with the same database. The wheel
check also exercises these HTTP routes in a temporary directory.

## Two-app check

Run python -B examples/handoff/validate.py for the standard Python path.
Run python -B tools/check_handoff.py for the optional Node and Chrome or
Edge check. Both use the same order dataset and workflow. See the
[integration example](examples/handoff/README.md).
