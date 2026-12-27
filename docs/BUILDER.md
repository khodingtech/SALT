# SALT Studio · Visual workflow builder

Start with Python 3.10+ and a modern browser. No cloud account, API key,
GPU, Node installation or new Python dependencies are needed.

From the Windows checkout, double-click **Start-Builder.cmd**. The launcher
creates studio-workflows and opens Studio on this computer. In the
portable kit, use **Start-SALT.cmd**. Keep the console open. To stop, return
to that console and press Ctrl+C. Keep the temporary session link private.

You can also use the existing Studio header. Choose **Workflow builder**.
The builder shares Studio's folder. For a different trusted workspace, create
a folder and use the command below from the checkout.

```powershell
mkdir my-workflows
python salt_studio.py --builder --folder my-workflows --db my-workflows/studio.db --open
```

With the [installed package](PLATFORM.md), use salt-studio with the same options.

## See it work

1. Open **Branch sales** and select **Run test**. The three fictional orders
   show Acornhoek leading at R2,100.50. Select a step to see its timing,
   settings and a preview of what it returned.
2. On **Inputs**, change the Polokwane sale to 2500.00. Run again.
   Polokwane should now lead. Try **Total sales by branch** for both amounts.
3. Switch to **Machine alerts**. With the fault set to Yes, run a test.
   The pending count is one. Change the fault to No and run again.
   The alert step is skipped and the pending count is zero.
4. Use **Blank workflow** to start from scratch. Click **Index a document**
   and then **Search documents**. Choose the second step in **Result** as
   the return value. Run the test and check the answer against the indexed
   text. Edit the question and try again.

## Edit and troubleshoot

Click a library entry to append it, or drag an entry into a gap.
Drag cards to reorder, or select a card and use Up and Down. Use Undo to
revert up to 15 recent changes. The sequence runs top to bottom.
References must point to inputs or earlier steps. For example,
answer.answer means the answer field of the step named answer.
Moving or deleting a step can break a later reference.

**Edit conditions** lets you skip a step or stop the run if a comparison
fails. For instance, enter inputs.fault under Run only when and true under
Equals. For a guard, set Stop unless to load.rejected and Equals to 0.
Leave a path empty to clear that condition. Use the advanced JSON editors
for nested parameters, custom input fields or changing a step ID. Apply the
JSON before closing the dialog. Update dependent references after renaming.

**Check steps** checks the structure, allowed methods, argument names and
reference order. Runtime values and field paths are checked during the test.
For a rejected sales row, read the record number and field in the result.
The default Load records step rejects the whole import if one row fails.
Use a JSON Boolean for the fault flag. A quoted value fails before saving.
If a step fails, later steps do not run. Step previews show up to 4,096
characters. The result panel shows up to 8,192 characters with a separate
download for the full return value.

## Keep and reuse work

**Save copy** writes a new name.pipeline.json to the Studio folder. Use a
new name for each revision. Save on a local volume that supports hard links,
such as NTFS. **Import / export** handles workflow and input JSON separately.
Export inputs before switching workflows or closing the tab. A saved workflow
contains literal step settings but excludes the separate input object.
When reopening a saved copy, keep the current inputs or import the matching
input file. Unsaved edits, test results and undo history disappear on reload.

Test runs use a new temporary folder every time. They never operate on your live
products. A cache entry is available only to later steps of the same test.
The machine example queues a local message and never controls a real device.
Export a checked workflow and run it with the [Pipeline CLI](PIPELINES.md)
in a project that permits those methods for persistent operations.
The builder supports 19 selected methods and up to 20 ordered steps.
Workflow files are limited to 256 KiB formatted, imports to 256 KiB per file
and requests to 512 KiB. Normal service and pipeline limits also apply.

Use fictional or authorized data only. Settings, exports and inputs can
contain private information. They are ordinary plaintext files. Review a
workflow before testing or sharing it. Scheduling requires enabling an
automation. Local events stay on your computer.

## Run a workflow again automatically

**Run test** stays temporary. **Automate** lets you enable a separate copy
that keeps its data. See [SALT Automate](AUTOMATE.md) for triggers, storage,
failure handling and how to stop.
