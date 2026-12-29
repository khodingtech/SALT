# Add SALT to a local app

Start with **Start-App-Check.cmd** in the kit root. It uses fictional orders,
checks the Python result and compares the complete JavaScript result when
Node.js is installed. No browser, account, GPU, database setup or API key
is required. Python 3.10+ with SQLite is required for both languages.
Use Node.js 18+ for the JavaScript adapter. This preview uses the
feature/salt-home code. The original 2.0.0 wheel predates these methods.

## Try the sample

From the extracted kit root, run any of these commands.

    python examples/app/demo.py
    node examples/app/demo.mjs
    python -I -B examples/app/check.py --require-node

Four rows produce three orders totalling R3,900.50. One row is repeated.
Acornhoek leads with R2,100.50. Keep orders.csv unchanged for this check.
To use another file, read it as UTF-8 in your own application.

## Python

Save this snippet in the kit root. If you installed the wheel built from
this branch, you can instead import SALT from salt_runtime.

```python
from pathlib import Path
from salt_services import SALT

app = SALT("shop")
text = Path("examples/app/orders.csv").read_text(encoding="utf-8")
print(app.sales.inspect(text))
report = app.sales.analyze(text, question="Total sales by branch")
print(report["issues"] if report["rejected"] else report["values"])
```

## Node.js

Save this as a .mjs file and run it from the kit root.

```js
import { readFile } from "node:fs/promises";
import { connect } from "./integrations/node/salt.mjs";

const app = connect("shop", {script: "./salt_services.py"});
const text = await readFile("examples/app/orders.csv", "utf8");
console.log(await app.sales.inspect(text));
const report = await app.sales.analyze(text, {question: "Total sales by branch"});
console.log(report.rejected ? report.issues : report.values);
```

The adapter starts a local Python process per call. It works in Node.js
where Python and the runtime are available. Browser-only applications need
a local backend. The working demo resolves paths from the script location
and uses connectProject with a restricted list of methods in salt.json.
Use that approach to expose only selected methods to a product. Keep paths,
interpreter options and project configuration under trusted host control.

## PowerShell with the installed branch package

The PowerShell module needs a Python environment with this branch's wheel
installed. The portable kit uses the Python and Node examples directly.
From the repository root with that environment active, use plain UTF-8
text so that file metadata stays out of the request.

```powershell
Import-Module ./integrations/powershell/Salt.psm1
$path = (Resolve-Path -LiteralPath "./examples/app/orders.csv").ProviderPath
$text = [System.IO.File]::ReadAllText($path, [System.Text.Encoding]::UTF8)
$request = @{ method = "sales.analyze"; params = @{ text = $text } }
$result = Invoke-Salt -Project ./examples/app/salt.json -Product shop -Request $request
if ($result.rejected) { $result.issues } else { $result.sales }
```

## Custom headers and errors

For a CSV headed Order,Store,Amount, supply the following mapping as
the Python columns keyword or the Node options.columns property.

```json
{"id":"Order","branch":"Store","sales":"Amount"}
```

Use style="decimal-comma" in Python or {style:"decimal-comma"} in Node
for semicolon-separated exports with decimal commas. Use UTF-8 text and
plain nonnegative rand amounts. Each order needs one ID. For line items
or refunds, prepare a suitable export first.

* Identical mapped records count once. Conflicts or invalid rows produce
  rejected and issues, with no sales total. Correct the file and retry.
* Bad headers, unsupported questions and invalid parameters raise ValueError
  in Python or reject the Node promise. Never treat an error as zero sales.
* Amounts are exact decimal strings. Keep them as strings for display.
  The table and raw CSV must each fit 256 KiB with at most 5,000 records
  and 200 branches. The bridge also limits the whole encoded JSON request
  to 256 KiB. Use Python directly when JSON overhead exceeds that limit.
* Each sales check runs in temporary storage. Avoid logging raw customer
  data. Reports can include branch names and the question.

## Other SALT tools

Use app.catalog() in Python or await app("catalog") in Node to list available
operations. The sales permissions in the example project can only inspect
and check CSV text, plus list allowed methods. The full library also
supports search, events, caching and pipelines. This is a local integration,
so you still control how your software stores and shares results.
