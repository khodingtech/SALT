# SALT Connectors · services.12 preview

A connector puts data from a file, another program or a database into a
workflow inbox. SALT saves each delivery locally, runs the workflow and
records the outcome. You can close your browser while Studio's console
is running. No cloud account, GPU, Excel installation or pip dependencies
are required. Use Python 3.10+ on an awake computer.

## Try it in Studio

1. Double-click **Start-Builder.cmd** in the checkout or **Start-SALT.cmd**
   in the extracted kit. Choose **Branch sales** and then **Connectors**.
2. Enter **shop**. Leave **Connector inbox** selected. Click **Create inbox**.
   It waits for data. Each inbox saves its own workflow and private data.
3. Use **Choose file** to send `examples/connectors/sales.csv`. In the
   portable kit you can use `examples/connectors/sales.xlsx` instead.
   The latest output should show Acornhoek at R2,100.50 across two orders.
4. Send `examples/connectors/more-sales.csv`. It adds one new sale.
   Polokwane should now lead with R2,700.00. Resending this file keeps
   the total unchanged. The displayed amounts refer to fictional sales.
5. For a different use case, choose **Machine alerts**, create an inbox
   named **pump** and send `examples/connectors/reading.json`. Expect
   one pending maintenance event. This example does not operate equipment.

After reopening Studio, choose **Connectors** and select the existing
inbox under saved automations. Use a new inbox name for a changed plan.
Use **Pause** to hold work. Press Ctrl+C in the console to shut down.

## Choosing an input

| Source | Data supplied to the workflow |
| --- | --- |
| CSV or XLSX | Rows replace the records input. Other settings such as the sales question come from the saved snapshot. |
| JSON or webhook | The complete input object replaces all inputs. |
| Read-only SQLite SELECT | Named columns become records and use the saved question. |
| REST GET from Python | A complete JSON object from a trusted endpoint. |
| SALT Connect | Each source event payload is one complete input object. |

Use a **Load records** step for tabular sources. CSV must be UTF-8 with
a comma separator. Excel accepts a single visible worksheet with headings
in the first row, no formulas and no merged cells. Only plain cell values
are read. Format IDs and dates as text before entering them. Display styles,
dates stored as numbers and currency formatting are not interpreted.
Use one row per order and unique text IDs. Corrections to an existing key
are rejected by the insert-only importer. Branch sales now rejects the entire
import for an invalid price, conflicting ID or invalid unit count. Inspect the
record and field in the failure preview, skip the failed delivery, then submit
the corrected file with a fresh name. A later workflow error can still follow
a successful import. See [recovery and corrections](RELIABILITY.md).

For a folder drop, copy a complete file under a **new filename** into
`studio-workflows/salt-automate/shop.inbox` in the checkout or
`workflows/salt-automate/shop.inbox` in the portable kit. Write under
a temporary extension first, then rename. Pick short names beginning
with a letter or digit. The worker scans alphabetically and accepts one
file per poll. Hidden names starting with a dot or tilde are ignored.
A previously accepted filename identifies a single delivery. For a file
with a changed size, timestamp or file identity, the worker rechecks the
parsed inputs. Different inputs raise a warning and are never requeued
under the same name. A restart also rechecks the folder. Always use fresh
names since an edit preserving all metadata can evade a running scan.
Studio uploads and folder drops use the same delivery identity. Original drop files stay in place. Archive processed files
yourself. Scanning stops above 100 directory entries until space is freed.

## Send a local webhook from Windows

In **pump**, click **Show local webhook**. Keep the URL and secret private.
Run these lines in a separate PowerShell window. Paste just the secret
after the word Bearer when asked for the key.

```powershell
$url = Read-Host "Local inbox URL"
$token = Read-Host "Inbox key"
$headers = @{ Authorization = "Bearer $token"; "Idempotency-Key" = "sensor-002" }
$body = @{ device = "pump-01"; event_id = "reading-002"; fault = $true; temperature = 82 } | ConvertTo-Json
Invoke-RestMethod -Uri $url -Method Post -ContentType "application/json" -Headers $headers -Body $body
Start-Sleep -Seconds 4
Invoke-RestMethod -Uri "$url/sensor-002" -Headers $headers
Remove-Variable token,headers
```

The loopback API is for programs on the same PC. Keep Studio running.
Credentials change after restart. Browser-origin requests are rejected.
An inbox token can submit work and read API receipts for that inbox only.
It cannot administer Studio. Do not expose the port to the internet.

- POST to `/v1/inboxes/{name}` with a JSON object, bearer token and
  Idempotency-Key. Use 1 to 96 ASCII letters, digits, dots, underscores
  or hyphens, beginning with a letter or digit.
- HTTP 202 means SALT saved the delivery. HTTP 200 on replay returns its
  existing receipt. A changed payload under the same key returns 409.
  If the queue is full, HTTP 429 means retry later with the same key.
- GET `/v1/inboxes/{name}/{id}` with the same bearer token for status and
  an output preview. A receipt's internal key includes a source prefix.
  Use the original ID in the URL. Preview text can be truncated.
  API clients should wait for a terminal status before treating work as complete.

## Integrate from Python

With the wheel installed and both inboxes created, run from the checkout
root. Change the workspace path for the portable kit. The Studio worker
processes queued work. A standalone Python program can instead call
`engine.tick()` to poll once or launch the Automate worker.

```python
from salt_runtime.services.automate import Automate

engine = Automate("studio-workflows")
c = engine.connectors
receipt = c.submit("pump", "sensor-003", {
    "device": "pump-01", "event_id": "reading-003", "fault": False, "temperature": 50
})
print(c.receipt("pump", receipt["key"]))
```

For an existing SQLite database with a compatible orders table, supply
the path and query from trusted host code. The query is bounded and
read-only. Use unique result column names matching the workflow schema.

```python
c.from_sqlite("shop", "orders-25", "orders.db",
              "SELECT id, branch, sales, units FROM orders WHERE units >= ?", (1,))
```

A trusted Python application can call
`c.from_api("pump", "meter-004", "http://127.0.0.1:9090/reading")`
if its own local API serves a complete JSON input object there. This is
one GET per call. HTTPS is also supported for a caller-selected endpoint.
No redirect following, remote polling service or paid service is configured.
Paths, network URLs and SQL are unavailable as browser workflow steps.

To move events from a registered product, use one consumer per source
topic. Keep the producer name stable and avoid routing loops.

```python
from salt_runtime import Connect
products = Connect().register("gateway", "gateway-data",
    methods=["events.publish", "events.pending", "events.ack"])
products.call("gateway", "events.publish", topic="readings", event_id="sensor-005",
              payload={"device":"pump-01", "event_id":"reading-005",
                       "temperature":83, "fault":True})
print(c.route(products, "gateway", "readings", "pump"))
```

SALT acknowledges the source once it has saved the delivery. A stopped
worker can process it later. A repeated transfer uses the same event
identity. Monitor failed deliveries at the destination.

## Limits and recovery

- Use trusted data and private local directories. Plans, inputs, results
  and event payloads are stored unencrypted. Avoid customer data for demos.
- Each inbox holds up to 64 unfinished deliveries. Each file and combined
  input must fit within 256 KiB, including JSON expansion. Tables are limited
  to 5,000 rows and 64 columns. Workbook contents must fit within 2 MiB
  uncompressed. Use the existing bulk data tools for larger imports.
- The queue is processed in acceptance order. A failed delivery stops its
  inbox while other workflows can continue. **Retry saved run** uses the
  same input. **Skip failed delivery** frees the queue for later work.
  Skipping keeps previously committed writes. Send corrected data under
  a new delivery ID. See [Automate](AUTOMATE.md) for crash and retry limits.
- Studio shows ten recent deliveries. The last 100 output previews per
  inbox are retained, each limited to 4,096 characters. Compact receipt
  IDs and fingerprints remain for duplicate detection and grow over time.
  Do not run older worker versions on an inbox workspace.
