# SALT Compute and SALT Cache

Imagine a shop dashboard showing stock, sales and returns. A single request
can calculate all three columns while reading each record once. If the next
request arrives before more stock is imported, SALT can return a saved copy.

This is an offline preview for trusted local products. It uses Python 3.10+
and SQLite. No worker pool, GPU, additional packages or cloud account are
required. [Install SALT or create a starter](PLATFORM.md).

## See it work

Double-click **Start-SALT-Demo.cmd** on Windows or run
`python salt_kit.py demo --open` in a source checkout. The fictional shop
processes three products. The second report should show zero rows scanned.
Run `python benchmark_compute.py` for the speed comparison.

## Add it to a Python app

With the services.10 wheel installed, run this in a fresh test folder.

```python
from salt_runtime import SALT

app = SALT("var/shop")
schema = {"sku": "text", "dept": "text", "units": "uint", "sales": "money"}

def stock(rows):
    app.data.import_csv("stock", "sku,dept,units,sales\n" + rows, key="sku", schema=schema)

def report():
    r = app.compute.summarize("stock", ["units", "sales"], group_by="dept", use_cache=True)
    print(r["cache"], r["rows_scanned"], r["results"][1]["groups"])

stock("A,Tools,2,15.50\nB,Tools,3,20.00")
report()  # stored, 2 rows, 35.50
report()  # hit, 0 rows, 35.50
stock("C,Tools,4,4.90")
report()  # stored, 3 rows, 40.40
```

Each result matches data.analyze for one column, in the requested order.
The rows field counts the input records. rows_scanned counts only records
read for this computation. Use 1–8 different numeric columns and up to
200 groups. Totals and means are strings. Money uses integer cents.
Calculations cover a committed snapshot, including rows already saved by
an unfinished import. Check data.status when a complete import is required.

Caching defaults to off. With use_cache enabled, SALT checks the dataset,
last inserted row sequence, ordered columns, grouping and algorithm version
inside the same read transaction. A new accepted row changes the key.
Other datasets, rejected rows and duplicates do not. A second revision
check prevents saving an older result if another import has advanced.
Reports expire after ten minutes. A result over 256 KiB, a concurrent
change or an unavailable write can produce skipped. The answer is still
returned. A hit can save substantial time on a large unchanged dataset.
For tiny tables or one-time requests, leave caching off.

SALT Data is insert-only. Direct SQL edits and replacing an open database
are unsupported and can invalidate this guarantee. Stop applications before
restoring a backup. After an external change, clear reports before reuse.

## Cache your own values

```python
app.cache.put("stock-view", {"filter": "Tools"}, ttl=60)
item = app.cache.get("stock-view")
if item["hit"]:
    print(item["value"])
print(app.cache.stats())
app.cache.delete("stock-view")
app.cache.clear(area="report")
```

An application key holds one JSON value up to 64 KiB. Use a lifetime of
1–86,400 seconds, default 300. A missing key gives {"hit": false}. A saved
null still counts as a hit. Expiry uses the computer's wall clock. Expired
entries disappear from reads and are removed on the next cache write.
clear() removes application values only. clear(area="report") removes
summaries only. Neither deletes source data. Use state.put for durable
settings and events for work that must be delivered.

Each product has a separate cache table in its data.db. App values and
computed reports each have their own allowance of 128 entries and 2 MiB of
encoded payload. Oldest writes leave first. SQLite metadata, file space
retained after deletion and journals are additional. Cache calls may create
data.db. Monitor shows unexpired counts and combined payload bytes. Old
revisions can count until expiry or eviction. Storage is plaintext.
Do not store secrets. Concurrent callers can compute the same result twice.

## Prepare inputs for AI

```python
batch = app.compute.embed_many(["stock alert", "order received", "stock alert"])
print(batch["positions"])  # [0, 1, 0]
ordered = [batch["vectors"][i] for i in batch["positions"]]
```

This uses [SALT's local sparse lexical embeddings](PLATFORM.md). Only exact
duplicate strings share a calculation. Each batch accepts 1–128 texts,
up to 8 KiB each and 64 KiB together. Each text needs an indexable word.
One invalid input rejects the batch. This operation writes nothing to disk.
Unique inputs may be slightly faster with individual embed calls.

## Connect other products

Existing salt.json projects must explicitly allow the new methods. Grant
compute.summarize only to callers allowed to see aggregate dataset values
and grouping labels. It includes optional writes to the report cache.
compute.embed_many uses supplied text. Grant cache.get, cache.put,
cache.delete, cache.stats and cache.clear individually as needed.
cache.clear can clear either area for that product. The starter enables
summaries and cache statistics for shop, and text batches for desk.

After running the starter main.py, send the following JSON to
`salt-services --project salt.json --product shop` on standard input.
Node callers can pass the array to the [Connect adapter](../integrations/node/salt.mjs).
The second result should report a hit.

```json
{"batch":[
  {"method":"compute.summarize","params":{"dataset":"products","columns":["quantity"],"use_cache":true}},
  {"method":"compute.summarize","params":{"dataset":"products","columns":["quantity"],"use_cache":true}},
  {"method":"cache.stats"}
]}
```

## How the benchmark works

Seven trials measure median wall time on disposable 10-row and 10,000-row
datasets, including opening SQLite connections. Import and cache clearing
are excluded. It checks matching results for three separate analyses,
one combined scan, a first cache write and a repeat read. Separate text
trials compare 120 unique inputs and 120 inputs with 12 distinct strings,
including reconstruction of the ordered results. Speed depends on the
computer, data and repeat frequency.
