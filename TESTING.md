# SALT testing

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

Run only from the candidate tree after it is available locally. The public
v0.5.4 revision lacks the new benchmark and tests. Use a fresh directory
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
