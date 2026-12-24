# Local SDK v1

Use Python 3.10+ with SQLite. Build and install the wheel using the
[PowerShell instructions](../TESTING.md). The runtime needs no network
connection, credentials or third-party packages. Use trusted local database
paths. The client stores an absolute path and opens connections per call.

## Embed SALT

```python
from salt_runtime.sdk import API_VERSION, Client, validate

client = Client("app.db")
print(client.transform("uppercase", ["Acornhoek", "SALT"])["results"])
print(validate("examples/hello.slt"))
report = client.run("examples/hello.slt", workers="auto", adaptive=True)
print(report["execution_id"], report["results"])
print(client.flow("examples/hello.flow.json", parallel=2)["outputs"])
```

Example paths assume the repository root. The installed wheel accepts your
own files. See [label normalization](../examples/sdk_labels.py) and
[workflow receipts](../examples/sdk_receipts.py). Run the receipt example
in a fresh directory. It acknowledges **all** pending events in receipts.db
after printing them. In production, deduplicate by event ID and acknowledge
only after durable delivery.

## Python contract

| Call | Behavior |
|---|---|
| `validate(path, workflow=False)` | Job identity, operation and total, or Flow identity and dependency waves with workflow=True. No database access. Flow output budgets are checked at execution. |
| `Client(database="salt.db")` | Local file shared by subsequent calls. In-memory SQLite is unsupported. |
| `transform(operation, items, batch_size=1)` | A list of strings and uppercase or sha256. Uses serial checkpoints for equivalent v1 jobs without extra metadata. |
| `serial(path, batch_size=1)` | Ordered results, execution_id, completed, newly_processed. |
| `run(path, workers=2, max_workers=4, adaptive=False, batch_size=None, schedule="fifo")` | Concurrent report with ordered results, execution_id and telemetry.newly_completed. Workers can be auto. max_workers limits automatic selection. Schedule may be balanced. |
| `flow(path, parallel=1, batch_size=1)` | flow_id, waves, steps and terminal outputs. See [Flow](FLOW.md). |
| `open_store(compact=False)` | Explicit [Store](STORE.md) initialization. Can migrate existing databases. Stop writers first. Call before processing to record new events. |

Options following the required method arguments are keyword-only. Serial and
concurrent jobs have separate checkpoints. Repeat a call with the same job,
engine and file to resume. Keep returned results private. Python callers
can catch InvalidWorkload, ExecutionError, StoreError, ValueError for bad
configuration, OSError for file access and sqlite3.Error for database issues.

## CLI on PowerShell

```powershell
python salt_sdk.py validate examples/hello.slt
python salt_sdk.py validate examples/hello.flow.json --workflow
python salt_sdk.py serial examples/hello.slt --db labels.db
python salt_sdk.py run examples/hello.slt --adaptive --workers auto --max-workers 4 --schedule balanced --db demo.db
python salt_sdk.py flow examples/hello.flow.json --parallel 2 --db flow.db
.\.venv\Scripts\salt-sdk.exe --version
.\.venv\Scripts\salt-sdk.exe serial examples/hello.slt --db labels.db
```

The installed salt-sdk accepts the same options. Use --help on any command.
Successful commands return exit 0 and one JSON object on stdout containing
api_version (1), command and report. Help and version are plain text.
CLI syntax errors exit 2. Workload, execution, configuration or storage
errors exit 1. Both return api_version and error on stderr. Integrations
should check api_version and tolerate extra fields. API version is independent
of the distribution version. Existing salt-serial, salt-runtime and salt-flow
commands keep their original output formats.

## Application services preview

For persistent app settings, device readings and Python or Node integration,
see [SALT as a library of local services](SERVICES.md).
