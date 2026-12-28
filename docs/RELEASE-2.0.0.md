# SALT 2.0.0

SALT lets apps share work on one computer. A shop can send orders to an
accounts app, recover after a restart and check that both apps agree on
the total. The runtime uses Python 3.10+ and SQLite. It needs no paid
services, internet connection or GPU.

## Try it on Windows

1. Download **SALT-2.0.0-Windows.zip** under Assets. Install Python with
   SQLite if needed. Check that `python --version` works in PowerShell.
2. Extract the whole ZIP into a new writable folder. Double-click
   **Validate-Integration.cmd**. The fictional shop and accounts app
   should agree on 11 unique orders worth **R8,425.50** after a restart.
3. Open **Start-SALT.cmd** to build a workflow. Choose **Branch sales**
   and **Run test**. In this smaller example, Acornhoek leads at R2,100.50.
   Stop the local server with Ctrl+C in its console when finished.

## Add SALT to a Python app

Download the wheel separately and run these commands from its folder in PowerShell.

```powershell
python -m venv .venv-salt
.\.venv-salt\Scripts\python.exe -m pip install --no-index --no-deps .\khoding_salt_runtime-2.0.0-py3-none-any.whl
.\.venv-salt\Scripts\salt-kit.exe demo
```

Compare `Get-FileHash .\SALT-2.0.0-Windows.zip` or the wheel hash with
**SHA256SUMS** to check the download.

## What changed since 1.1

- Monitor local products and exchange events with Connect. Use Structure
  to create a project and Bridge to call Python from Node or PowerShell.
- Chain steps with Pipeline, edit and test workflows in Studio, and run
  scheduled tasks or inbox imports while the worker is running.
- Import keyed records, summarise data, cache results and scan large CSV
  files in bounded blocks. Engine counts every row. The sales workflow
  counts unique order IDs. Money is summed as integer cents.
- Search local material with embeddings and retrieve passages for applications.
  Ask SALT answers a limited set of documentation questions with sources.
  It can decline unfamiliar questions. Node and pandas are optional.

## Existing users

Pause schedules, drain pending work and stop all writers. Back up the entire
workspace, including automation, inboxes and separate databases. Try 2.0 on
a copy. Use trusted local folders and keep Studio private.

Boolean conditions now require actual Boolean values. The sales template
rejects an invalid delivery as a unit. Custom Python imports still default
to partial batches. Check earlier sales against the original order IDs.
An upgrade does not correct prior entries. To roll back, stop all writers,
restore the old code with its matching backup and reconcile later deliveries.

[Upgrade and recovery](https://github.com/khodingtech/SALT/blob/v2.0.0/docs/RELIABILITY.md)
· [Integration example](https://github.com/khodingtech/SALT/tree/v2.0.0/examples/handoff)
· [Engine limits](https://github.com/khodingtech/SALT/blob/v2.0.0/docs/ENGINE.md)
