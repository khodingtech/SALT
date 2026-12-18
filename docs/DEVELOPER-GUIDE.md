# Python integration

Run from the repository root using Python 3.10 or newer. Keep salt.py,
salt_concurrent.py, worker_tuning.py, salt_validation.py and salt_errors.py together.

```python
from salt_concurrent import orchestrate
from salt_errors import ExecutionError, InvalidWorkload

if __name__ == "__main__":
    try:
        report = orchestrate("examples/hello.slt", "local.db", workers=2,
                             heartbeat_interval=7.5, max_task_attempts=8)
    except InvalidWorkload as error:
        print(error.code)
    except ExecutionError as error:
        print(error.code, error.counts)
    else:
        print(report["completed"], report["telemetry"]["newly_completed"])
```

Handle ValueError for bad settings and OSError or sqlite3.Error for local
storage failures. Never use untrusted paths for the database. The CLI run
command enables heartbeat by default. The Python API still requires opting
in to renewal. Use salt.execute for serial checkpoints. Reuse the same workload,
execution path and database to resume. Results are returned in index order.

A minimal .slt file contains UTF-8 JSON such as
`{"version":1,"operation":"sha256","items":["hello"]}`.
The version must be integer 1. Extra fields have no executable meaning and
affect the job identity. See [limits](KNOWN-LIMITATIONS.md).
