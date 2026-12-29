# SALT Home

This Studio preview brings the tools in SALT 2.0.0 together. Use a new
folder for a first visit. Open Start-SALT.cmd on Windows. On other systems
run the following commands from a trusted checkout with Python 3.10+ and SQLite.

    mkdir studio-workflows
    python salt_studio.py --home --folder studio-workflows --db studio-workflows/studio.db --open

Use the full private link printed in your console. The app runs only on
this computer. The browser connects to a local Python process. Existing
automations in the selected workspace can run while Studio is open.
Closing the browser does not stop them. Stop Studio with Ctrl+C in its console.

## Try one task

| Task | What to do | What to look for |
| --- | --- | --- |
| Compare sales | Run the example. Change the first order to 900 and rerun. | Acornhoek leads at R2,100.50, then both branches tie. |
| Search documents | Change Fridays to Mondays in the sample passage. | The answer follows your edit and names its source. |
| Test an alert | Switch the signal from fault to no fault. | One local message becomes zero in a new test. |
| Connect two apps | Run the stock handoff. | The desk acknowledges a low-stock notice and the repeat scan reads zero rows. |
| Resume a job | Run the three-label example. | One label finishes first, two after restart and none on replay. |

The examples use temporary local folders. Use fictional values. Home does
not keep a run history. For the first three examples, **Edit workflow**
takes the current values to the builder using one temporary browser session
entry. Export inputs separately if you want to retain them. The workflow
builder lets you add operations and explicitly enable recurring jobs.
Open Execution for saved .slt workloads, history, backups and resource usage.

## Build on the example

Expand **Use this in your software**. Copy the Python example or download a
starter ZIP for sales, documents or machine alerts. Both use the standard
sample values. The ZIP includes a workflow, inputs, access permissions,
Python entry point and smoke test. No active databases or edits are exported.

Extract the ZIP so its salt-business, salt-documents or salt-machine folder
sits directly beside Start-SALT.cmd. Open that folder and double-click
Run-Project.cmd. It uses the kit's src folder without a package download.
For a separate installation use the SALT wheel from the
[2.0.0 release](https://github.com/khodingtech/SALT/releases/tag/v2.0.0)
and run python main.py inside your project. Project runs retain state under
var. Keep it private and use new identifiers for new facts.

The offline guide answers questions about SALT. The library search lists
registered service methods. Some services are restricted to trusted Python
code. A pump signal in Home is a supplied flag. For a simulated series with
fault detection, open Start-Pump.cmd and follow the [pump guide](../examples/pump/README.md).

## Check your own sales CSV

From Home, choose **Open sales CSV** and **Try sample data**. Confirm the
three columns and choose **Check and answer**. Four sample records give
three orders, one repeat and R3,900.50 in sales. Acornhoek leads at R2,100.50.

For a real file, export a UTF-8 CSV with one row per order. Keep the ID as
text. Remove unnecessary personal information. Choose comma-separated
with a decimal point or semicolon-separated with a decimal comma. Use
nonnegative rand amounts with up to two fractional digits. Leave out
currency symbols, grouping marks and refunds. Check each suggested
column. Different branches must have different names. Capitalisation
matters when grouping. Blank lines are ignored.

Try "How many orders?", "Average sales", "Total sales in Acornhoek" or
"Which branch sold the least?". The question parser recognises a small
set of patterns. The table always shows the whole file. Each calculation
uses only the three selected columns. Identical orders after normalisation
count once. A changed branch or amount under an existing ID blocks totals,
as does any rejected record. Review the first 50 issues, correct the CSV
and select it again. Avoid using this with order lines that share IDs.

The file is sent only to the local Studio process. Each question uses a
fresh temporary database. The JSON report includes the question, branch
names and aggregates. Keep downloaded reports private. Clear the file
when done. Limits include 256 KiB for both input and expanded table,
5,000 nonblank records, 64 columns and 200 branches.

### Use the same check from Python on this branch

Run with the branch package available on your Python path.

```python
from pathlib import Path
from salt_runtime.services.sales import analyze_csv

raw = Path("examples/connectors/sales.csv").read_bytes()
columns = {"id": "id", "branch": "branch", "sales": "sales"}
report = analyze_csv(raw, columns, "Total sales by branch")
print(report["issues"] if report["rejected"] else report["values"])
```
