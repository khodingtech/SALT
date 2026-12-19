# Python integration

See [SDK v1](SDK.md) for the Client API and unified CLI.

Use Python 3.10+ with SQLite. See [build and verification](../TESTING.md)
to create a wheel. For an offline install with the local wheel directory:

```powershell
python -m pip install --no-index --no-deps --find-links dist khoding-salt-runtime==1.2.0.dev2
salt-serial examples/hello.slt --db demo.db
salt-runtime run examples/hello.slt --db demo-concurrent.db
python -m salt_runtime run examples/hello.slt --db demo-concurrent.db
```

Provide a path to your own v1 workload outside the checkout. The wheel
installs only salt_runtime and its console commands. Existing imports such as
`from salt import execute` continue working from the full source tree.
The distribution is a local build and has not been uploaded to PyPI.

```python
from salt_runtime import orchestrate, ExecutionError, InvalidWorkload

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
in to renewal. Use salt_runtime.execute for serial checkpoints. Reuse the same workload,
execution path and database to resume. Results are returned in index order.

A minimal .slt file contains UTF-8 JSON such as
`{"version":1,"operation":"sha256","items":["hello"]}`.
The version must be integer 1. Extra fields have no executable meaning and
affect the job identity. See [limits](KNOWN-LIMITATIONS.md).
