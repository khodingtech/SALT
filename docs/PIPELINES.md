# SALT Structure, Pipeline and Bridge

SALT is a local toolkit for building software. Use Structure to start a
project, Pipeline to run steps and Bridge to call those steps from other
programs. The same tools can process shop records or handle equipment alerts.
This release runs on a trusted computer using Python 3.10+ with SQLite.

## Five-minute tour

From this checkout in PowerShell, try the following in a new directory name.

```powershell
python salt_kit.py showcase
python salt_kit.py init my-shop --template business
cd my-shop
python ../salt_kit.py pipeline salt.json app pipelines/main.json --inputs inputs/sample.json --dry-run
python ../salt_kit.py pipeline salt.json app pipelines/main.json --inputs inputs/sample.json
python ../salt_kit.py question salt.json app orders "What is the total sales by branch?"
cd ..
```

With the [wheel installed](PLATFORM.md), replace python and the script path
with salt-kit. You can also run python main.py in a generated project with
that interpreter. Run python -m unittest discover -s tests there to test it
in disposable storage. Structure refuses to overwrite an existing folder.

In the business example Acornhoek sold R1,200.50 and R900.00. Polokwane sold
R1,800.00. Acornhoek leads with R2,100.50. These are fictional rand amounts.
SALT calculates with the stored amounts and assumes no currency by itself.
Repeat the workflow. Existing order IDs prevent duplicate rows. New orders
need fresh IDs. Changed rows with an existing ID are rejected. Inspect
the issue field on a failed atomic import. Use data.issues for partial imports. The first successful run saves a
summary, a calculated answer and its lexical embedding in state under
last_report. Check that key with state.get. State versions advance on each
save, even if the underlying rows are unchanged.

| Project location | What to change |
| --- | --- |
| salt.json | Allowed calls and product storage |
| inputs/sample.json | Fictional input records or device readings |
| pipelines/main.json | Steps, conditions and selected output |
| adapters/ | Python source readers or device integration |
| services/ | Product rules |
| tests/ | Checks against disposable storage |
| var/ | Private local databases |
| docs/ | Units, input definitions and limitations |

Keep sample files fictional. Keep live data outside source control. Use
sources you have permission to process. Avoid storing personal details that
are unnecessary for the requested calculation. SALT files are plaintext.

## Get answers from records

Use data.answer with the dataset name and a short English question. For
example, try "How many rows?", "Total sales", "Average units by branch",
"Minimum sales", "Maximum units" and "Which branch had the highest total
sales?". Lowest total works too. Use unambiguous column names containing
letters, digits or underscores. All tied winners are returned. Up to 200
groups are supported. The answer includes the dataset, sequence of the last
accepted row, row count, metric, groups and counts, plus import warnings.
Rejected input counts cover import history and may include repeated errors.

Questions are calculated from accepted records in a single SQLite snapshot.
An incomplete import may yield a partial answer. A question scans the data
independently of cached reports. Unsupported questions fail explicitly.
There is no forecasting, causal inference or automatic date filtering.
Use a source query to select a period before importing into a fresh dataset.
Use rag.answer for document passages and citations.

## Sources in Python

Run after installing the wheel. Source adapters reuse SALT Data validation,
batch commits and replay behavior. Inputs are bounded to 50,000 rows and
2 MiB after CSV conversion per call. Partition larger inputs by stable key.
Column names must match exactly. Text is trimmed and newlines normalized.
Use text for identifiers and decimal strings for money. Null or empty cells
become rejected required values. Missing columns stop the whole input.
Review inserted, rejected and complete before using an import.

```python
from salt_runtime import SALT
data = SALT("var/business").data
fields = dict(key="id", schema={"id":"text", "branch":"text", "sales":"money"})
info = data.import_records("orders", [
    {"id":"001", "branch":"Acornhoek", "sales":"1200.50"},
    {"id":"002", "branch":"Polokwane", "sales":"900.00"}], **fields)
print(info)
print(data.answer("orders", "total sales by branch"))
```

For an existing SQLite file with your own orders table, use a read-only
parameterized query. Only trusted Python code can specify paths and SQL.
The adapter permits SELECT and a limited set of common functions, with an
instruction budget. It does not accept arbitrary database servers. Use
trusted files and queries only. Keep the source separate from SALT storage.

```python
info = data.import_sqlite("orders_dec", "shop.sqlite",
    "SELECT id,branch,sales FROM orders WHERE sold_on>=? AND sold_on<? ORDER BY id",
    params=("2026-12-01", "2027-01-01"), **fields)
print(info)
```

If Pandas is already installed in the same Python environment, use it for
optional processing. The core runtime never imports it unless requested.
The DataFrame index is ignored. Preserve leading zeros by using text IDs.
Frames are returned in pages of up to 50 records. Money remains text until
explicitly converted. Pause writes for a consistent export across pages.

```python
import pandas as pd
frame = pd.DataFrame([{"id":"A1", "branch":"Acornhoek", "sales":"100.50"}])
print(data.import_frame("frame_orders", frame, **fields))
for page in data.frames("frame_orders"):
    print(page.groupby("branch").size())
```

## Define a workflow

Each version 1 JSON file contains 1–20 ordered steps and one output path.
Here the caller supplies a question and SALT embeds the calculated answer.

```json
{
  "version": 1,
  "steps": [
    {"id":"answer","method":"data.answer","params":{"dataset":"orders","question":{"$ref":"inputs.question"}}},
    {"id":"vector","method":"rag.embed","params":{"text":{"$ref":"answer.answer"}}}
  ],
  "output":"vector"
}
```

Use SALT(folder).pipeline(plan, inputs) in a trusted host, or
Connect.load("salt.json").pipeline("app", plan, inputs) for scoped access.
In a step, a single $ref object can select inputs, earlier results or a
zero-based list entry such as answer.values.0.value. IDs start with a
letter. Use letters, digits and underscores. All step methods must be
enabled for the selected product. Use when to skip a step on a mismatch
and require to stop the workflow. For example, add
`"require":{"ref":"load.rejected","equals":0}` to the step after import.
A zero-rejection guard on a CSV or records import now implies atomic loading
unless that step explicitly sets atomic to false. Direct Python calls retain
the previous partial import default. See [delivery rules](RELIABILITY.md).
When supplied, Boolean input flags used in conditions must be true or false.
Skipped steps yield null. Dry runs check names, references, method permissions
and argument signatures. Data-dependent field paths and values are checked
when used. Only catalogued calls can run. No embedded code or SQL is evaluated.

Input and plan each have a 4 MiB encoded budget. Expanded parameters per step
and cumulative result data each have a 4 MiB limit. Service limits also apply.
A run returns ok, the step trace and either output or a failure code.
Inspect ok even when the bridge call itself succeeded. A failed step stops
later steps. Previous commits remain. A response_limit can occur after a
write. Before retrying, inspect saved state and reuse stable IDs. Independent
steps can see different snapshots during concurrent writes. Use one writer
for consistent multi-step reporting. SALT Flow remains available for
checkpointed job dependencies. Pipeline does not provide workflow-wide rollback.

## Process local events

Create a machine project with `salt-kit init meter --template machine`.
Run the following in its folder with SALT installed. A new incoming event
runs the workflow. The machine's own fault flag determines whether it queues
a maintenance alert. It never controls the equipment.

```python
from salt_runtime import Connect
from pathlib import Path
import json
router = Connect.load("salt.json")
plan = json.loads(Path("pipelines/main.json").read_text(encoding="utf-8"))
reading = {"device":"pump-01","event_id":"alert-42","fault":True,"temperature":78}
router.call("app", "events.publish", topic="sensors", event_id="in-42", payload=reading)
print(router.consume("app", "sensors", plan, limit=5))
print(router.call("app", "events.pending", topic="maintenance"))
```

Or drain an existing queue using
`salt-kit consume salt.json app sensors pipelines/main.json --limit 5`.
Each invocation takes up to ten pending objects. It stops at the first
failure and confirms only successful inputs. A crash after output and before
confirmation can replay a step. Use one consumer per topic, distinct stable
input and output IDs, and idempotent actions. Avoid circular routing.
The consumer reserves acknowledgment and permits only fixed, different
single-event output topics. A host app or local scheduler must invoke it.
There is no always-on service, hosted webhook or drag-and-drop editor.

## Bridge clients

From the generated business folder, with SALT installed, use the repository's
[integrations](../integrations) folder one directory above. Point python at
the interpreter with the wheel. From Node.js 18+ in an .mjs file, use

```js
import {connectProject} from "../integrations/node/salt.mjs";
import {readFileSync} from "node:fs";
const read = path => JSON.parse(readFileSync(path, "utf8"));
const app = connectProject("salt.json", "app");
const run = await app.pipeline(read("pipelines/main.json"), read("inputs/sample.json"));
console.log(run.ok ? run.output.answer : run.error);
```

From PowerShell use

```powershell
Import-Module ../integrations/powershell/Salt.psm1
$request = @{
    method = "data.answer"
    params = @{dataset="orders"; question="total sales"}
}
Invoke-Salt -Project salt.json -Product app -Request $request
```

The same request accepts a pipeline object and an inputs object in place
of method and params. Any language can send one UTF-8 JSON request on
standard input to salt-services --project salt.json --product app. Requests
must fit 256 KiB. The response contains version 1 and result or error.
Use the Python adapters for larger inputs and SQL or DataFrame access.
