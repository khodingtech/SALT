# SALT reliability preview · 1.1.0+services.12

## Start with fictional data

On Windows, extract into a new writable folder and open Start-SALT.cmd
in the portable kit or Start-Builder.cmd in a source checkout. Use Python
3.10+ with SQLite. The base library works offline without a GPU, cloud
account or required third-party Python packages.

1. Choose Branch sales and Run test. Acornhoek should lead at R2,100.50.
2. Change one price to invalid text. Testing should stop at Load records
   with the first invalid record and field. The import saves no new rows.
3. In Machine alerts, toggle the fault flag. True queues one local event
   and false queues none. A quoted "true", number or missing flag must
   fail before the reading is stored. No physical equipment is controlled.
4. For a scheduled test, create a fresh inbox. Drop a complete file once.
   Replacing its data under the same name should warn you. Rename the
   replacement for a new delivery. Archive old files outside the inbox.
5. Stop Studio with Ctrl+C when finished. The browser tab is only a view.

## How to read and correct sales

Branch sales counts unique order IDs in the saved dataset. A repeated ID
with identical values is a duplicate. A different amount for that ID is
a conflict. The duplicate figure sums duplicate rows in completed and
in-progress import history. Replaying an identical completed import
reuses its receipt and does not increment that figure. Engine counts
every CSV row, including repeats, and reports counting as all_rows.

For a rejected delivery, inspect the record number, field and reason.
Correct the original source. Skip the failed delivery, then submit the
corrected file under a new name with the same original order IDs.
A retry reuses the original input. Skip frees the queue and does not
reverse a previously committed step. If the failure happened after
Load records, check the saved orders before submitting any correction.

For an already committed incorrect sale, pause the job. Save a stopped
copy of the workspace. Reconcile the source files by order ID, correct
the source ledger and replay the reviewed set in a new, empty inbox.
Compare the IDs, order count and totals by branch before switching.
Keep the old copy for review. Never assign a new ID to an old sale
just to bypass an ID conflict. No past entries are removed by this update.

## Integration contract

- Python data.import_csv and data.import_records still default to partial
  batches. Pass atomic=True for one transaction within the existing file
  limits. An atomic row error raises ExecutionError with code batch_rejected
  and counts containing record, field and reason. Record numbering starts
  at 1 after the header. No rejected import checkpoint remains. Structural
  input errors can fail earlier. A batch limit cannot split an atomic load.
- The business template and new Studio load steps explicitly use atomic mode.
  A saved plan that requires load.rejected equal to integer zero also uses
  it unless atomic is explicitly false. Custom partial imports retain their
  old behaviour. Each successful workflow step commits independently.
- Atomic imports use separate checkpoint IDs. Existing rows remain keyed
  by the original identifiers. Resolve unfinished jobs before changing code.
- Input conditions comparing against Boolean values require Boolean input.
  Check the issue field on failure. Open a saved plan without input for a
  structure check and test it with real input types before enabling it.

## Upgrade and rollback

Pause schedules, clear pending deliveries and stop all writers. Copy the
complete workflows folder, or studio-workflows in a checkout, including
salt-automate and the .inbox folders. Also copy any separate app data folders.
The Studio runtime backup alone excludes scheduled jobs. Keep the previous
code and original workspace together. Treat data and reports as private.

Try the update on a separate copy with external producers stopped. Reconcile
all earlier skipped imports before using totals. Verify the receipts, saved
rows and pending event IDs before resuming jobs. To roll back, stop every
writer and reopen the pre-upgrade copy with its matching code. Reconcile
new deliveries separately. Never point an old worker at an upgraded inbox.

## Local qualification

In a checkout run python -B -m unittest discover -s tests -v and
python benchmark_ask.py. The eight audit questions are regression checks.
They do not predict general question accuracy. For the laptop check, run
Start-Engine.cmd three times and compare results, elapsed time and total
memory in Task Manager. Then run the following command in PowerShell.

    python salt_engine.py benchmark --rows 1000000 --trials 3 --open

Check that totals agree, the desktop stays responsive and a stopped copy
can resume with no additional duplicate orders or alerts. Hosted Windows
tests exercise three Python versions. They do not measure laptop speed.
