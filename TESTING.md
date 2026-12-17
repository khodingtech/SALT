# SALT v0.1 — how to test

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
