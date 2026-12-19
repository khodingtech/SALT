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

## Analytics and exports

In Studio, choose **Import**, open **examples/shops.csv**, select **units**
and choose **Numeric summary**. Group by **town**. Acornhoek has two rows
with a sum of 19, average of 9.5, minimum of 7 and maximum of 12. Change
the exact-match filter to recalculate. Page through ten results at a time.
Each download contains all results for the current selection.

Run these commands in PowerShell from the checkout, using fresh output paths.

```powershell
python salt_data.py examples/shops.csv --column units --operation summary --group-by town --out totals.csv
python salt_data.py examples/shops.csv --column shop --operation count --group-by town --out counts.json
python salt_data.py examples/shops.csv --column shop --operation lowercase --where town --equals Acornhoek --out names.json
python -B -m unittest discover -s tests -v
python benchmark_data.py
```

| Operation | Result |
| --- | --- |
| summary | Count, sum, average, minimum and maximum of the selected numeric values |
| count | Number of selected rows, including blanks and duplicates |
| absolute | Absolute value of each number |
| round | Round each number to two decimal places using ties to even |
| trim | Remove surrounding whitespace from each text value |
| lowercase | Lowercase each text value |

Only summary and count accept --group-by. Groups follow first appearance,
with exact matching. Filters run before numeric conversion. Numeric inputs
accept a sign, decimal point and optional exponent, at most 80 characters,
30 integer and 18 fractional places. Blank or invalid numbers stop the report.
Averages use up to 18 decimal places with ties to even. Trailing zeros are
omitted. With no matches, an ungrouped summary returns zero count and sum
and leaves the other statistics empty. Grouped output has no records.

JSON counts are integers. Other numeric results use decimal strings for
precision. CSV quotes each field and prefixes formula-like text with an
apostrophe. Use JSON to preserve such text exactly. Review untrusted data
before opening it in spreadsheet software.

Reports use the existing import limits and a 16 MiB serialized output limit.
They are calculated in memory without SQLite or resumable checkpoints.
Studio recalculates downloads from the selected file snapshot. Use the
uppercase and SHA-256 operations with .slt output for checkpointed jobs.

The grouped benchmark validates 100 group totals and counts over 100,000
CSV rows in each of five runs. The median on the Linux development host
was 166.06 ms including parsing, aggregation and JSON serialization.
File reads, writes and browser transfer are excluded.
