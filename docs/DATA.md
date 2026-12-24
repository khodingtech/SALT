# SALT Data preview

A small shop receives a CSV of stock from a supplier. SALT checks the fields,
stores new products locally, flags mistakes and remembers which batches were
saved. Another app can pick up the job later using the same application folder.
The importer is a Python library. It also works from PowerShell and the
[local Node adapter](../integrations/node/salt.mjs). No Studio window or
internet connection is needed.

## See the result in under a minute

From this checkout with Python 3.10+ and SQLite, run the temporary demo.

```powershell
python salt_data.py demo
```

It pauses after two records and resumes the five remaining records. Four
products are stored, one duplicate is skipped and two records are flagged.
Record 3 has a negative quantity. Record 6 changes the quantity for an existing
stock code. A repeat processes zero new records. The temporary database is
removed when this demonstration exits.

With the preview wheel in your current folder, use a fresh virtual environment.

```powershell
python -m venv .venv-data
.\.venv-data\Scripts\python.exe -m pip install --no-index --no-deps .\khoding_salt_runtime-1.1.0+services.2-py3-none-any.whl
.\.venv-data\Scripts\salt-data.exe demo
```

## Integrate with Python

Use a private local directory for each application. The Python code below runs
with the wheel installed, from any working directory.

```python
from salt_runtime import SALT

data = SALT("shop-data").data
report = data.import_csv(
    "stock", "sku,item,quantity,price\n001,Paint,10,220.00\n002,Brush,-2,18.50\n",
    key="sku", schema={"sku": "text", "item": "text", "quantity": "uint", "price": "money"},
)
print(report)
print(data.rows("stock"))
print(data.issues(report["import_id"]))
```

The same API can accept equipment readings. Give each individual reading a
stable text ID. Use a separate dataset and an integer field for a measurement
such as temperature in tenths of a degree. A sensor ID on its own cannot
distinguish two readings from the same instrument.

## Share an import between Python and JavaScript

From the repository root run the following using a fresh demo-data folder.
Keep the original CSV unchanged between commands.

```powershell
python salt_data.py import examples/stock.csv --schema examples/stock.schema.json --folder demo-data --dataset stock --key sku --batch-size 2 --max-batches 1
node examples/import_stock.mjs demo-data
node examples/import_stock.mjs demo-data
```

The Node sample requires Node 18+ and a working Python command. Set
$env:SALT_PYTHON to your interpreter path if necessary. Without Node, repeat
the Python command without --max-batches to finish, then inspect the output.

```powershell
python salt_data.py rows --folder demo-data --dataset stock
```

Use the import_id from the report with the status and issues commands.

```powershell
python salt_data.py status --folder demo-data --import-id YOUR_IMPORT_ID
python salt_data.py issues --folder demo-data --import-id YOUR_IMPORT_ID
```

## Import rules

- The dataset name, key and column names are case sensitive. Use a text key so
  leading zeroes survive. The first import fixes the schema for a dataset.
- CSV uses UTF-8 with an optional initial BOM, a comma delimiter and a header.
  All named columns must appear once. Order is flexible. Cells and headers
  are trimmed. All values are required. Blank data records are rejected.
- Text keeps internal whitespace. int accepts signed whole numbers, uint
  nonnegative whole numbers, both within the JavaScript safe integer range.
  money accepts nonnegative values with up to 15 whole digits, a decimal point
  if needed and up to two fractional digits. It stores exact strings such as
  19.90. Leave currency symbols and thousands separators out.
- A record is one CSV entry after the header. A quoted multiline field is part
  of one record. Issues identify the first error per rejected record. Empty
  fields, invalid numbers and wrong column counts do not stop later entries.
  Invalid UTF-8, parsing errors and header errors stop before any import writes.
- Within a dataset, the first committed version of a key wins. Identical
  normalised records count as duplicates. Conflicting values produce
  key_conflict and never overwrite existing rows. This is an insert-only
  staging service. Stock adjustments require separate business logic.
- Replay with the identical text, dataset, key and schema. The fingerprint
  ignores an initial BOM and schema map ordering. CRLF and CR are converted
  to LF throughout, including quoted fields. Other changes to file contents
  produce another import. Correcting rejected rows and importing
  the file again can add new keys. Previous reports remain available.
- Counts are cumulative for the import except newly_processed and batches,
  which describe this call. A complete report can include rejected rows.
  Check rejected before using the results. Readers can see committed partial
  imports. A batch saves rows, errors and progress in one SQLite transaction.
  After a stop, SALT reparses the file, skips committed records and resumes.
- data.rows and data.issues return 25 items by default, up to 50. Pass the
  last sequence (rows) or record (issues) as after to fetch the next page.
  data.status returns null for unknown imports. No retention policy is applied.
- Limits include 2 MiB of CSV text in Python, 50,000 data records, 64 columns,
  160 UTF-8 bytes per identifier, a 64 KiB encoded row and a structural budget.
  Batches default to 100 records and permit 1 to 1,000. The local JSON bridge
  limits the entire request to 256 KiB including escaping. It accepts text
  only, with no file path access. Use Python directly for larger inputs.
- data.db is a separate unencrypted SQLite file. Close writers before copying
  the application folder. An intact database and local filesystem are required
  for recovery. Reading this file does not require Studio or the AI model.
  Treat stored text as data if exporting it to another application.

## Local verification

```powershell
python -B -m unittest discover -s tests -p test_data.py -v
python benchmark_data.py
```

The tests terminate a child process after inserting a row inside a batch,
before its commit. They check the preceding batch survived, unfinished rows
were rolled back and the resumed totals agree with an uninterrupted import.
The benchmark times a synthetic 10,000-row file and its replay on this host.
