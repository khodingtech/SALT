# SALT as a library of local services

SALT gives developers building blocks they can plug into software, apps and
systems that collect data from equipment. The host product owns its user
interface and business rules. SALT can save the product's state, hold events
until a consumer is ready and resume supported work after interruptions.

**Preview 1.1.0+services.11** builds on the Ask SALT experiment. It runs on
a single trusted computer with Python 3.10+ and SQLite. It needs no cloud
account, GPU, running Studio window or third-party Python runtime packages.
Node.js is optional for the JavaScript example. Studio remains the local
interface for inspecting runtime jobs. It does not display application data.

## Start with a real use case

A shop wants its receipt settings to survive restarts. A maintenance business
wants its dashboard to show a reading that arrived while the dashboard was
closed. Each can use one service independently.

| Need | Python | Local JSON and Node |
| --- | --- | --- |
| Save and reload a JSON document | state.put, state.get | state.put, state.get |
| Collect readings or other application messages | events.publish | events.publish |
| Inspect the latest reading or process a backlog | events.latest, events.pending, events.ack | Same methods |
| Reuse completed text processing | jobs.transform | jobs.transform |
| Validate job files and link workflow steps | validate, jobs.run, flow | Separate salt-sdk command |
| Verify or back up a job database | jobs.open_store | Python only |
| Ask a question about SALT | ask | ask |
| Import a CSV and inspect rejected records | data.import_csv, data.rows, data.issues, data.status | Same methods |
| List local bridge methods | catalog | catalog |

## Two-minute demo from the project folder

Run the shop twice in Windows PowerShell. The second launch reads the first
launch's saved settings. No installation step is needed for these examples.

```powershell
python examples/shop.py
python examples/shop.py
```

Next, simulate three temperature readings in a Python program. Close it before
starting the Node app. These programs share the same local folder.

```powershell
python examples/machine_gateway.py demo-data
node examples/monitor.mjs demo-data
python examples/machine_gateway.py demo-data
node examples/monitor.mjs demo-data
```

In a new folder the first monitor run processes 3 readings. The next processes
0 because the gateway reused the original event IDs. The latest sample remains
20.1 °C. Use a new folder to repeat from scratch. The simulator does not
connect to equipment. A real installation needs an adapter that reads the
vendor's documented data format and supplies a stable ID for each measurement.

## Add SALT to a Python product

Use the preview wheel from a trusted build. Run the following inside the
directory holding the wheel. The virtual environment keeps the preview separate.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --no-index --no-deps .\khoding_salt_runtime-1.1.0+services.11-py3-none-any.whl
```

Or build a wheel from this branch with setuptools 64+ and wheel available.

```powershell
python -m pip wheel . --no-index --no-deps --no-build-isolation -w dist
```

In your application choose a fixed private local folder. For this example use
the same working directory on each launch.

```python
from salt_runtime import SALT

salt = SALT("shop-data")
salt.state.put("receipt", {"currency": "ZAR"})
print(salt.state.get("receipt")["value"])
salt.events.publish("stock", "delivery-102", {"item": "paint", "units": 8})
print(salt.events.pending(topic="stock"))
print(salt.jobs.transform("uppercase", ["paint", "bolts"])["results"])
```

For concurrent editors, pass expected_version=0 to create a key or use the
version returned by get to update it. On ConflictError, reload and reconcile.
Without a version the last committed write wins. An absent key returns None.
A stored null has a version and a value of None. State retains the latest
value only. There is no automatic document history.

## Add SALT to a Node application

Copy [the adapter](../integrations/node/salt.mjs) into a Node 18+ application
and use a Python interpreter with this wheel installed. The adapter is supplied
in the repository separately from the wheel. No npm install is necessary.

```js
import {connect} from "./salt.mjs";
const call = connect("shop-data", {python: ".venv/Scripts/python.exe"});
console.log(await call("catalog"));
console.log(await call("state.get", {key: "receipt"}));
```

Other local languages can launch salt-services --folder shop-data, write a
single UTF-8 JSON request to standard input and close it. Read one JSON reply
on standard output. For example, send the following.

```json
{"method":"state.get","params":{"key":"receipt"}}
```

A successful reply includes version 1 and result. A failed call exits with
code 1 and includes version 1 and an error code, such as conflict,
invalid_request or storage_error. Transport failure can occur after a commit.
Use stable event IDs and check current state before retrying writes. Use the
Python API for high-frequency work. The Node adapter starts Python for each
call. The bridge targets trusted desktop and backend applications. It supplies
no HTTP endpoint, browser sandbox integration, credentials or remote access.

## Operating rules

- Use a separate folder per application. A folder is an organisational boundary.
  The operating system controls access. These databases contain plaintext.
- app.db stores state and application messages. jobs.db holds SALT execution
  results. data.db holds CSV records and progress. These files do not share transactions. The Store API and Studio
  backups cover runtime data only. Stop all writers before copying a folder.
- Each event ID is unique across the application folder. A retry with the same
  topic, ID and payload reuses the first receipt. Different contents raise
  ConflictError. Use a new ID for each genuine new reading. Never reuse IDs
  based only on the measured value.
- Pending events have a single acknowledgement stream. A read does not reserve
  anything. Commit the receiving application's work before acknowledging.
  Deduplicate by event ID in the consumer because it can crash before ack.
  Acknowledged payloads remain on disk for deduplication and latest queries.
  Plan retention and monitor disk use before sustained operation.
- Keys, topics and IDs take up to 160 UTF-8 bytes each. JSON values are bounded
  to 64 KiB encoded, 16 nested levels and a structural budget. Keep numbers
  finite and within the safe integer range. Prefer strings for large IDs.
  A bridge request is at most 256 KiB. Read up to 50 pending events at a time.
- Keep machine integration read-only. This preview excludes hardware drivers,
  safety controls, real-time guarantees, external delivery, automatic sync,
  multi-user hosting and general-purpose AI. The assistant reads bundled
  SALT guides only. The two job operations are uppercase and sha256.

## Engineering direction

The reusable library is the product. Use Studio to demonstrate and inspect it.
For a new service, start from two applications needing the same capability.
Specify inputs, failure behaviour, restart semantics, operating limits and
a working example before adding it to the catalogue.

| Proposed next step | Evidence needed before shipping |
| --- | --- |
| More data tools | Pilot the CSV importer with anonymised supplier files and measure rejected rows |
| Device adapters | Read a documented device export and prove that disconnects and duplicates are handled |
| Event retention | Bound disk growth while preserving a declared replay window |
| Cross-device sync | Show explicit pairing, conflict resolution and recovery after an offline period |
| More language clients | Run the same contract tests from each supported language |

## Verification

From this checkout run the source tests. Run the package test using an
interpreter with the wheel installed. Omit --node for Python-only validation.

```powershell
python -B -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -I tools/check_services_install.py --node
```

### Data preview update

[The CSV importer](DATA.md) adds a third, independent local file, data.db.
It handles typed, insert-only datasets and resumable imports. The CSV example
uses shop stock. It can also import other data with a stable text identifier.

## Monitor and Connect preview

See [the platform guide](PLATFORM.md) for named products, batch requests,
one-way event relay, monitoring, data analysis and the new knowledge.db file.
