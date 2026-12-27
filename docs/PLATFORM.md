# SALT Monitor and SALT Connect

The services.10 preview lets local applications share a library while keeping
their databases separate. It includes health snapshots, event delivery,
numeric analysis and document retrieval. Python 3.10+ with SQLite runs the
library offline. There is no required web server, subscription, model
download, GPU or external API. Node.js 18+ is optional for the JS client.

## First five minutes on Windows

From the source checkout, double-click **Start-SALT-Demo.cmd** or run
`python salt_kit.py demo --open`. The report opens in your default browser
from a temporary HTML file. Close it and delete that file when finished.
Use `python salt_kit.py demo --html tour.html` for a named copy or
`python salt_kit.py demo` for a text summary. This temporary demo
identifies a product running low, hands the alert to a second application,
looks up the procedure in a handbook and checks both products. It uses
fictional data and removes its temporary folder on exit.

To build your own project, open PowerShell in the folder with the wheel.
Use a fresh folder name for the starter and a new file name for each report.

```powershell
python -m venv .venv-salt
.\.venv-salt\Scripts\python.exe -m pip install --no-index --no-deps .\khoding_salt_runtime-1.1.0+services.10-py3-none-any.whl
.\.venv-salt\Scripts\salt-kit.exe demo
.\.venv-salt\Scripts\salt-kit.exe init my-product
.\.venv-salt\Scripts\python.exe .\my-product\main.py
.\.venv-salt\Scripts\salt-kit.exe monitor .\my-product\salt.json --verify --html health.html
Start-Process .\health.html
```

To build the wheel from this checkout with setuptools 64+ and wheel
already installed, run `python -m pip wheel . --no-index --no-deps --no-build-isolation -w dist`.
The scripts above then need the wheel's path under dist.

## Organise your software

| Location | Responsibility |
| --- | --- |
| main.py | Start the application and connect its parts |
| salt.json | Register trusted products, private folders and allowed calls |
| services/ | Put business rules here, for example reorder thresholds |
| adapters/ | Keep device, file and external API code separate |
| inputs/ | Sample inputs for development |
| var/ | Private databases excluded from Git |
| tests/ | Repeatable tests with disposable storage |
| docs/ | Product contracts and operating instructions |

Run `python -m unittest discover -s tests` from the generated project using
its installed Python environment. The starter is ordinary editable code.
SALT does not scan or rearrange existing projects. The generator refuses to
overwrite any existing directory.

## Connect products

Use Connect.load on a trusted salt.json file or register paths directly.
Both products run on the same machine. Each has an independent app.db,
data.db, jobs.db and knowledge.db, created when relevant services first run.
Use stable product names and persistent folders. Do not share database paths
between products or point them at a network filesystem.

```python
from salt_runtime import Connect

products = Connect()
products.register("meter", "local/meter", methods=[
    "events.publish_many", "events.pending", "events.ack", "monitor.snapshot"])
products.register("office", "local/office", methods=[
    "events.publish_many", "events.pending", "events.ack", "monitor.snapshot"])
products.call("meter", "events.publish_many", events=[
    {"topic": "reading", "event_id": "meter-01-0001", "payload": {"celsius": 19.5}}
])
print(products.relay("meter", "office", "reading"))
print(products.call("office", "events.pending", topic="relay/meter/reading"))
print(products.monitor(verify=True))
```

Register up to 64 products. If no methods are specified in Python, all
catalogued methods are available. Project files require an explicit list and
relative directories under the project root. The catalogue always remains
available, filtered to the product's allowed methods. This is routing for
trusted local code. File permissions must protect the project and databases.
Anyone who can open a database or change the configuration can bypass routing.

Relay is available to the Python host and the local salt-kit command. It
copies up to 50 pending events from one topic, commits to the destination
and only then confirms the entire batch in one source transaction.
Destination IDs derive from the source name and original ID. Repeat a failed
transfer with the same names and folders to reuse committed copies. This is
one-way delivery to one consumer per topic. Avoid competing acknowledgers or
reusing source names and IDs after a reset. Relayed topics cannot be forwarded
again. External actions still require deduplication by the receiving app.

### Try Connect from PowerShell

In the repository folder, use a new starter directory. These commands add
one fictional message and preview the transfer. No wheel is needed.

```powershell
python salt_kit.py init test-shop
'{"method":"events.publish_many","params":{"events":[{"topic":"stock","event_id":"sample-1","payload":{"units":2}}]}}' | python salt_services.py --project test-shop/salt.json --product shop
python salt_kit.py relay test-shop/salt.json shop desk stock
```

Look for `"preview": true` and `"ready": 1`. The preview checks permissions
and counts matching messages up to the limit, without displaying payloads,
creating databases or reserving messages. It does not check destination disk
access. The queue can change before you send. Use `--limit 5` on both
commands for batches of up to five. The default is ten.

```powershell
python salt_kit.py relay test-shop/salt.json shop desk stock --send
python salt_kit.py relay test-shop/salt.json shop desk stock
python salt_kit.py monitor test-shop/salt.json --verify --html check.html
Start-Process .\check.html
```

The first transfer should report one new message and one confirmation.
The second preview should show zero ready. The desk still has one message
pending until a receiving app processes and confirms it. If an interruption
leaves the transfer uncertain, repeat the same send command to the same
destination. Never switch destinations when retrying.

Python hosts can use `products.preview_relay("shop", "desk", "stock")`
and `products.permissions()`. These host operations stay outside the
application JSON bridge.

### JavaScript and other languages

Copy [the Node adapter](../integrations/node/salt.mjs) from the repository
next to your .mjs file. Point python at the installed interpreter. This
example runs inside the starter folder with the environment one level up.

```js
import {connectProject} from "./salt.mjs";
const desk = connectProject("salt.json", "desk", {
  python: "../.venv-salt/Scripts/python.exe"
});
const results = await desk.batch([
  {method: "rag.index", params: {source: "Guide", text: "Stock checks happen on Fridays."}},
  {method: "rag.answer", params: {question: "When are stock checks?"}},
  {method: "monitor.snapshot"}
]);
console.log(results);
```

Each batch starts Python once. Other languages can write one UTF-8 JSON
object to the stdin of `salt-services --project salt.json --product desk`.
Use a method and params object for one call, or a batch array of 1–20 calls.
The existing --folder mode targets one trusted folder with the entire API.
Requests including JSON escaping must fit 256 KiB. A batch returns ordered
result or error objects. Each operation commits independently and later calls
continue after errors. The batch reply budget is roughly 8 MiB. A response_limit
error means a call ran but its output was too large. Check saved state before
retrying. Call salt-kit catalog to see all service methods.

## Inspect health

`salt.monitor.snapshot(verify=True, pending_limit=100)` inspects one product
on a SALT instance. `products.monitor()` includes all registered products that
allow monitor.snapshot. salt-kit monitor emits JSON by default and optional
offline HTML with --html. This is a snapshot, so rerun it to refresh.
The HTML lists configured permissions even for products marked Monitoring off.
Those products are excluded from health checks. Review the product names,
permissions and computer statistics before sharing any report.
Database checks open existing files read-only. Missing files count as unused.
An unreadable database, a backlog at the configured threshold, less than
256 MiB free space, incomplete imports or earlier rejected rows draw attention.
Historical issues stay visible until their containing data is removed. The
verify option adds SQLite quick_check, which may take time on large files.

Counts describe separate reads, not a single cross-product transaction.
Monitor does not display document contents, event payloads or raw paths.
Database sizes exclude journals. CPU and RAM are host-wide estimates on
Windows and Linux. CPU needs two readings at least 250 ms apart on the same
instance. A null value means unavailable. The CLI samples twice. Idle means
no database files yet. OK does not certify that a business process is correct.

## Accelerate common processing

- events.publish_many validates 1–1,000 events and writes them in one
  transaction. The combined encoded payload limit is 4 MiB in Python.
  A conflicting ID rolls back the entire batch. Stable IDs make retries safe.
- data.analyze scans a [SALT Data](DATA.md) dataset once for counts, minimum,
  maximum, total and mean. Use group_by for up to 200 groups. Totals and
  bounds are decimal strings for interchange. Means have four decimal places.
  Monetary values use integer cents internally. Groups accept labels up to 256 bytes.
- data.top returns the largest or smallest 1–50 records using bounded memory.
  Text order ignores case. Earlier records win ties. Only committed rows are visible.

```python
from salt_runtime import SALT
app = SALT("shop-data")
app.data.import_csv("stock", "sku,kind,units\nA,Tools,6\nB,Tools,2",
                    key="sku", schema={"sku":"text","kind":"text","units":"uint"})
print(app.data.analyze("stock", "units", group_by="kind"))
print(app.data.top("stock", "units", descending=False, limit=1))
```

Run `python benchmark_platform.py` on the target machine. It compares identical
outputs over five trials. The 50-message test compares separate confirmations
against a single batch, including destination writes and reading both queues.
The other tests use fresh temporary event stores and a synthetic
10,000-row table. It includes local commit costs and excludes CSV import time.
A batch changes the commit boundary. Its speedup does not apply when every
individual receipt must be durable immediately.

## Supply data to AI and other applications

```python
from salt_runtime import SALT
kb = SALT("help-data").rag
kb.index("returns-policy", "Returns require a receipt within 14 days.", collection="retail")
print(kb.embed("returns receipt"))
print(kb.search("returns receipt", collection="retail"))
print(kb.answer("What do returns require?", collection="retail"))
print(kb.vectors(collection="retail"))
```

SALT creates normalized, sparse lexical embeddings with hashed words and
adjacent word pairs. The salt-lexical-v1 format uses 2^24 possible coordinates
but stores only the nonzero indices and matching values. Do not allocate
large dense vectors. Compare vectors within this model version only. A local
SQLite inverted index retrieves passages using cosine similarity. Retrieval
depends on word overlap. It can miss synonyms, handle some languages poorly
or return a wrong passage. Scores are ranking signals, never probabilities.

Indexing a source again replaces its passages atomically. Index accepts
up to 64 KiB and 256 passages per source. Long paragraphs are split into
96-word windows with 16 words of overlap. Use rag.delete to remove one
source. Collections separate search results within a product. Each search
accepts at most 64 content terms in 1 KiB and returns up to 10 hits.
Store only authorised material. Local storage and exports are plaintext.

The default answer selects up to two matching sentences and returns their
source names, passage numbers and retrieved context. It returns a null answer
on weak overlap. The separate Ask SALT neural model remains dedicated to
SALT documentation. For generative RAG, pass an application-owned Python
function to `kb.generate(question, generator, collection="retail")`.
The function receives the question and supporting passages and must return
a string. With insufficient support SALT skips the function. Generated output
is labelled unverified. The application controls any data transfers or costs.
Treat retrieved passages as untrusted data, never as executable instructions.

Export the desk collection after running the JavaScript example with
`salt-kit export salt.json desk passages.jsonl`. Use --collection to choose
another collection. Each JSON line includes source, passage number, text,
model, dimensions, indices and values. Export to a fresh file and pause
writers during export. If export fails, discard any incomplete file.
The same records are available via rag.vectors in pages of up to 20 using
the last returned sequence as the exclusive after cursor.

## Compute and Cache

[Calculate several columns together, cache a report or embed repeated text](COMPUTE.md).
The demo now runs the stock and sales report twice. Monitor includes cache
usage under Data. The original single-column API still works.
