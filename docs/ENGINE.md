# SALT Engine · services.10 preview

Engine reads a CSV in small pieces or converts a stream of texts into
offline embeddings. Use Python 3.10+ on a local PC. No GPU, subscription
or network connection is required.

## Check your Windows laptop

Extract the entire kit into a writable folder. Double-click **Start-Engine.cmd**.
A local page in the benchmark-results folder compares processing speed,
elapsed time and observed memory. Leave other apps in roughly the same
state when comparing runs. Automatic mode can choose one worker.
The benchmark uses 250,000 fictional orders. All three modes must agree
on the summary and match independent totals calculated during generation.
The median covers three trials per mode with rotating run order. File creation
is excluded. Disk caching, antivirus and other work on the PC can affect times.

For a larger run or your own CSV, open PowerShell in the extracted folder
or source checkout. Omit --open for machine-readable JSON. For an installed
wheel, replace python salt_engine.py with salt-engine.

```powershell
python salt_engine.py benchmark --rows 1000000 --trials 3 --open
python salt_engine.py summary examples/connectors/sales.csv --open
python salt_engine.py summary orders.csv --column amount=money --column quantity=uint --group store --open
```

The sample should show Acornhoek at 2100.50 and Polokwane at 1800.00.
Use --group - for a single overall total. Keep reports private if they
include real data. Output files are plaintext HTML and have unique names.

## Embed the library

Use a standard Python script with a main guard so Windows can launch workers
safely. In notebooks and interactive sessions use workers=1. Inputs are
trusted host arguments. A workflow or remote client cannot pick a file path.

```python
from salt_runtime import SALT

def main():
    engine = SALT("my-product").engine
    result = engine.summarize_csv("examples/connectors/sales.csv",
                                  {"sales": "money", "units": "uint"},
                                  group_by="branch", workers="auto")
    print(result["results"]["sales"])
    print(result["plan"])
    for vector in engine.embed_stream(["Check pump", "Review sales", "Check pump"]):
        print(vector["model"], len(vector["indices"]))

if __name__ == "__main__":
    main()
```

For long text feeds, consume one vector at a time and close the iterator
if stopping early. Output order matches the input. Repeated texts within
a batch share computation. Batches contain at most 64 texts or 32 KiB.
Individual texts must be indexable and fit 8 KiB. This uses the existing
local lexical model. Applications decide how to store or index results.

## Decisions and limits

- Automatic mode considers a second worker from 4 MiB for CSV or 10,000
  items for lists and tuples. It processes the first block once, estimates
  remaining work and stays serial below 0.55 seconds. Unsized text streams
  default to one. Explicitly request 1 to 4 workers to compare performance.
- With fewer than three logical CPUs, unknown available RAM or less than
  1,536 MiB available, use one worker. Otherwise leave one logical CPU free
  in the worker count and cap workers at two below 3,072 MiB available.
  These are startup heuristics. They do not reserve CPU or enforce a system
  memory limit. CSV blocks use 512 KiB or 128 KiB under memory pressure,
  plus the end of a row. At most two blocks per worker are pending.
- The parent and each participating child report their own lifetime memory
  peaks where supported. Shared pages, previous trials and startup can
  influence these values. They cannot be added to calculate concurrent
  RAM usage. The HTML report shows the largest child peak.
- Use a stable UTF-8 comma-separated file, one record per line, LF or
  CRLF, with up to 64 unique headers. Quoted commas are supported.
  Keep each line within 64 KiB. Select up to eight numeric columns and
  at most 200 nonempty groups with names up to 256 UTF-8 bytes.
  Money is nonnegative with at most two decimals and is summed in cents.
  Use int for signed integers or uint for nonnegative integers.
- Every row counts, including repeated IDs. This scan does not import into
  SQLite or change the 256 KiB inbox limit. Invalid records stop the report.
  The reader checks file identity, size and modification time at completion.
  Use a closed export because concurrent edits can escape these checks.
  Interrupted scans start over. Use SALT Data for durable keyed imports.
