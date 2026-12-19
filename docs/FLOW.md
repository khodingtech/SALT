# SALT Flow v1

From the repository root in PowerShell, use a fresh database for the first run.

```powershell
python salt_flow.py run examples/hello.flow.json --db flow-demo.db --parallel 2
python salt_flow.py run examples/hello.flow.json --db flow-demo.db --parallel 2
```

With the wheel installed, use `salt-flow` in place of `python salt_flow.py`.
The Python API is `salt_runtime.flow.run(path, database, parallel=2, batch_size=1)`.

The [example](../examples/hello.flow.json) uppercases two independent lists
and hashes the three strings. The first run processes six items across three
steps. The second reports zero newly_processed for every step. Outputs contain
the results of terminal steps. Each step also reports a serial execution ID.

## Workflow rules

- Use JSON with version 1 and a steps object of 1 to 128 entries. Names start
  with an ASCII letter followed by up to 63 letters, digits, underscores or hyphens.
- Each step uses uppercase or sha256 and exactly one of items (strings) or
  needs (a nonempty list of distinct step names). A join concatenates parent
  lists in needs order, preserving item order. It never sorts by finish time.
- Cycles, missing parents and more than 100,000 item transformations across
  the graph fail before execution. SALT input limits also apply to each step.
  Flow checks the 32 MiB aggregate output budget before starting each wave.
  Later validation failures can leave earlier checkpoints intact.
- Independent steps run in waves using 1 to 8 threads (default 1). Each wave
  must succeed before the next starts. Other submitted steps may finish after
  a peer fails. Parallelism does not guarantee faster execution.

## Recovery

Use a trusted local SQLite file and one workflow coordinator per database.
Repeat the command after interruption. SALT rebuilds the plan and reads
committed results. Only unfinished items need processing. A larger
`--batch-size` can increase recomputation after interruption. There is no
background restart service. An empty step has no rows and is trivial to replay.

The definition, step name and resolved inputs identify checkpoints. Reordering
JSON object keys or changing parallelism preserves identity. Changing the
definition creates a new workflow identity and retains old rows. Protect
database files as they contain intermediate results. To collect result events,
initialize the database with Store before running Flow. No schema change is
required. Event order across parallel steps depends on commit timing.
