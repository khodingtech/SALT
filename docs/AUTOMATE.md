# SALT Automate · services.11 preview

SALT can repeat a workflow while your PC is awake. It works offline with
Python 3.10+ and SQLite. There are no extra packages, GPU requirements,
service subscriptions or automatic Windows startup tasks.

## Try a machine alert in five minutes

1. Extract the portable kit and double-click **Start-SALT.cmd**. From the
   source checkout use **Start-Builder.cmd**. Keep the console open.
2. Choose **Machine alerts**. Select **Run test**. The fictional pump has
   a fault, so you should see one pending alert in temporary storage.
3. Choose **Automate**, enter **pump**, choose **When the input file
   changes** and select **Enable automation**. Wait for **Completed**.
   This first real run saves a reading and a pending local event. No
   email or text message is sent.
4. In the kit, open `workflows/salt-automate/pump.inputs.json` in a text
   editor. In the checkout, start in `studio-workflows` instead of
   `workflows`. Change `reading-001` to `reading-002`, change 78 to 82
   and save. The next run should show two pending alerts.
5. Select **Pause**. Change the ID again and set `fault` to `false`.
   Save. The history should stay the same until you select **Resume**.
   The new reading should then leave the pending count at two.
6. Press Ctrl+C in the console to stop the worker. Reopen the same folder
   to continue. Pause any schedules you want to keep stopped.

For a sales demo choose **Branch sales**, enable a one-minute schedule
named **shop** and look for Acornhoek at R2,100.50. Subsequent runs
reuse the same three orders. To receive new orders choose a file trigger
with a new name. Supply new unique order IDs. Existing IDs are insert-only.
An app can read a saved report using the same local library.

```python
from salt_runtime import SALT
shop = SALT("studio-workflows/salt-automate/job-shop")
print(shop.state.get("last_report")["value"]["answer"])
```

## What stays on disk

Enabling stores a snapshot of the steps and inputs under the workspace's
`salt-automate` folder. Later edits in the builder leave the snapshot
unchanged. To replace a workflow, pause it and enable another under a
new name. Each name gets separate data in its own job folder. Keep the
whole workspace private. It contains unencrypted data, including values,
step results, previews and any watched input files. Use a trusted local
directory. Opening Studio there starts enabled schedules. Only open
workspaces you trust. The Studio workload backup excludes this folder.
Stop workers before copying the entire folder for a backup.

Only the 19 reviewed builder operations are available. Workflow files
cannot choose shell commands, SQL, URLs or paths. The current limit is
32 schedules per workspace, 20 steps per plan and 256 KiB each for the
plan and inputs. The Studio request must also fit within 512 KiB.
The history keeps 100 attempts per name. The latest output preview shows
up to 4,096 characters. Stored records, events and indexed documents can
grow over time. Monitor disk space.

## Timing and recovery

- Studio checks about every two seconds, running one workflow at a time.
  Closing the browser leaves the console running. Timers count from the
  previous completion. After downtime each overdue timer runs once.
- File watches compare the latest file contents. They can miss intermediate
  saves. Use UTF-8 JSON objects and replace the complete file in one move.
  A missing or malformed file waits for correction. For a stream where
  every reading matters use durable events and distinct IDs.
- Storage errors cause two automatic retries after 5 and 15 seconds.
  A process interruption resumes on the next poll with the same saved
  inputs. Three attempts exhaust the automatic budget. Bad inputs, conflicts
  and failed conditions stop the job for review. Other schedules can run.
- **Retry saved run** reuses the original inputs and completed steps.
  **Run now** starts fresh and reads the current file if configured.
  Use it after correcting a failed file. Earlier writes remain committed.
  Pausing lets an in-flight attempt finish.
- SALT records state updates and their completion together. Other services
  commit separately. A crash between a write and its completion record
  may repeat that step. Use stable event IDs for retries, fresh IDs for
  different events and stable record keys. A replay can refresh a cache
  expiry or change an import count. There is no whole-workflow rollback
  or universal exactly-once guarantee.

## Run without the browser

Create schedules in Studio, then close its console before using a separate
worker. From the checkout, use these commands as needed. The installed
wheel exposes the same commands as `salt-automate`.

```powershell
python salt_automate.py list --folder studio-workflows
python salt_automate.py history pump --folder studio-workflows
python salt_automate.py tick --folder studio-workflows
python salt_automate.py worker --folder studio-workflows
```

Use `pause`, `resume`, `retry` or `now` with a name as in the history
command. A worker or tick must run to execute queued work. From Python
you can also register a plan directly.

```python
from salt_runtime.services.automate import Automate
from salt_runtime.services.structure import template
engine = Automate("studio-workflows")  # existing local folder
engine.create("demo", *template("business"), seconds=60)
engine.tick()
print(engine.view("demo")["preview"])
```

## Receive separate deliveries

Use [Connectors](CONNECTORS.md) for files and app requests that must be
queued separately. Each inbox uses one of the 32 schedule slots. Inboxes
wait for their first delivery. They never run the builder's sample inputs
on creation. Use one worker version across all processes in a workspace.
