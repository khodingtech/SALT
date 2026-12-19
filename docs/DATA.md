# SALT data import preview

Studio and the salt-data command turn one column into a standard v1 workload.
Each selected value becomes one input. The runtime applies uppercase or SHA-256
when you run the workload. Saving a workload copies the inputs into the file.
Keep it private if the dataset contains sensitive information.

## Try it in Studio

From the source checkout, run this command in PowerShell.

```powershell
python salt_studio.py --folder examples --db data-demo.db --open
```

Click **Import** and open **examples/shops.csv**. Choose **shop** as the
column, filter by **town**, and type **Acornhoek**. Review the two matching
inputs and choose **Review workload**. Save under an unused name, then run.
Expect MARKET and BAKERY, EAST in that order. Run again to reuse checkpoints.
Studio previews the first ten inputs. Both the uploaded file and resulting
workload must fit the 256 KiB editor limit. The browser sends the file to the
local Studio server. Previewing alone saves nothing.

## PowerShell from the source checkout

```powershell
python salt_data.py examples/shops.csv --column shop --where town --equals Acornhoek --operation uppercase --out shops.slt
python salt_concurrent.py run shops.slt --db shops.db --workers 2
python salt_concurrent.py run shops.slt --db shops.db --workers 2
python -B -m unittest discover -s tests -v
python benchmark_data.py
```

With the wheel installed, use salt-data and salt-runtime in place of the two
Python scripts. Pick a new .slt path on a filesystem supporting hard links.
The importer refuses to overwrite existing files. Omit both filter flags
to keep all records. Matching is exact and case-sensitive. Duplicates,
input order and whitespace are preserved. Empty matches generate an empty
CLI workload. Studio requires a match before review.

## Data rules

- Use UTF-8 with an optional BOM. CSV needs a header and equal-width records.
  Quoted commas and multiline fields are supported.
- JSON needs a nonempty array of objects with identical keys. Key order may
  vary. Use strings or numbers. Numeric spelling is preserved as text.
  For example, `[{"town":"Acornhoek","shop":"Market","units":12}]`.
- Use 1–256 unique nonblank field names up to 128 characters. All records
  are checked before saving, including those excluded by the filter.
- The CLI reads at most 16 MiB and accepts up to 100,000 records. CSV is
  capped at one million commas including quoted ones. JSON uses SALT's
  structural limit of 200,000 container starts and unquoted commas.
  Selected inputs must also fit v1 size limits, including 12 MiB total.
- This preview processes one dataset in memory. Recovery starts when the
  saved workload runs. Changes to the source require another import.

## Benchmark scope

The benchmark verifies ordered output on each of five in-memory projections.
A Linux Python 3.12.14 development run measured a median of 47.67 ms for
100,000 CSV records and 135.44 ms for 40,000 JSON records, keeping half in
each case. File I/O, Studio, SQLite and execution are excluded. The two
inputs differ in size. These measurements are local reference points.
