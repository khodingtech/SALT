<p align="center">
  <img src="docs/brand/readme-mark.png" width="144" alt="SALT project mark">
</p>

<h1 align="center">SALT</h1>

<p align="center">
  <strong>Reliable local workflows. Durable data. Connected applications.</strong><br>
  Khoding Technologies · South Africa
</p>

<p align="center">
  <a href="https://github.com/khodingtech/SALT/releases/tag/v2.0.0"><img src="https://img.shields.io/badge/Version-2.0.0-2e84d3?style=flat-square" alt="Version: 2.0.0"></a>
  <a href="docs/DEVELOPER-GUIDE.md"><img src="https://img.shields.io/badge/Python-3.10%2B-3b82f6?style=flat-square" alt="Python: 3.10+"></a>
  <a href="docs/STORE.md"><img src="https://img.shields.io/badge/Local--first-SQLite-38b7ca?style=flat-square" alt="Local-first: SQLite"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-Proprietary-555555?style=flat-square" alt="License: Proprietary"></a>
</p>

<p align="center">
  <a href="https://github.com/khodingtech/SALT/actions/workflows/windows-platform.yml"><img src="https://github.com/khodingtech/SALT/actions/workflows/windows-platform.yml/badge.svg?branch=main" alt="SALT platform reliability on Windows"></a>
</p>

<p align="center">
  <a href="https://github.com/khodingtech/SALT/releases/tag/v2.0.0"><strong>Download</strong></a> ·
  <a href="docs/SDK.md">Python SDK</a> ·
  <a href="docs/STUDIO.md">Studio</a> ·
  <a href="ARCHITECTURE.md">Architecture</a> ·
  <a href="SECURITY.md">Security</a> ·
  <a href="LICENSE">License</a>
</p>

**SALT** is an offline-first Python library from Khoding Technologies. It lets applications process data, connect to each other, search documents and run workflows that can resume after an interruption.

**License:** [Proprietary — all rights reserved](LICENSE). Third-party components retain their own license terms.

## [Download SALT 2.0.0](https://github.com/khodingtech/SALT/releases/tag/v2.0.0) · [Upgrade guide](docs/RELIABILITY.md)

On Windows, extract the Windows ZIP and run **Start-SALT.cmd** or double-click **Start-Studio.cmd** in this checkout. On Linux run `python3 salt_studio.py --folder examples --open`. See [Studio](docs/STUDIO.md) for local access, monitoring and recovery.

![Studio showing measured benchmark history](docs/studio-history.png)

## SALT Runtime 2.0.0

[Install and upgrade](docs/RELEASE-2.0.0.md) · [Build and test](TESTING.md) · [Recovery](docs/RELIABILITY-GUARANTEES.md)

## Python SDK

[Use the SDK](docs/SDK.md) for local applications. Try `python salt_sdk.py validate examples/hello.slt` without opening a database.

## SALT Flow

Run [the example pipeline](examples/hello.flow.json) with `python salt_flow.py run examples/hello.flow.json --db flow.db --parallel 2`. Repeat the command to resume. See [Flow](docs/FLOW.md) for checkpoint and dependency rules.

## Mission
Run deterministic jobs on a trusted local machine with limited connectivity. Keep progress across process restarts using SQLite.

## Principles
- Zero required spending or subscriptions
- Local-first development on modest hardware
- Open, measurable benchmarks against existing approaches
- Explicitly allowed workloads only; no arbitrary execution from untrusted task files

## Initial milestone
Build a small, testable `.slt` workload runner with durable task state and restart recovery.

## Status
The concurrent runner supports lease recovery and [v0.5.1 execution telemetry](docs/V0.5.1-TELEMETRY.md). [Adaptive batching](docs/V0.5.2-BATCHING.md) and [worker auto-tuning](docs/V0.5.3-WORKERS.md) are opt-in.

The [v0.5.4 balanced scheduler](docs/V0.5.4-SCHEDULING.md) is optional.
FIFO remains the default.

## Store

[Store](docs/STORE.md) adds opt-in versioned SQLite state, result events,
outbox acknowledgments and verified snapshots. Opening a legacy database
through Store explicitly upgrades it. Ordinary runner commands keep the
legacy format on fresh databases.

## v0.6 modular foundation

The source checkout runs directly. Keep the legacy scripts, _salt_compat.py
and src/ together. To use the runtime from other Python applications, see
the [installation guide](docs/DEVELOPER-GUIDE.md). No runtime dependencies
outside Python 3.10+ with SQLite are required.

```python
from salt_runtime import orchestrate
report = orchestrate("examples/hello.slt", "local.db", workers=2, heartbeat_interval=7.5)
print(report["completed"])
```

## v0.5.5 reliability baseline

Run these compatible commands from this directory.

```powershell
python salt_concurrent.py run examples/hello.slt --db example055.db --workers 2
python -B -m unittest discover -s tests -v
```

Start with [testing](TESTING.md), [developer integration](docs/DEVELOPER-GUIDE.md)
and [migration](docs/MIGRATION.md). Review the [candidate report](docs/V0.5.5-RELIABILITY.md),
[execution guarantees](docs/RELIABILITY-GUARANTEES.md), [limits](docs/KNOWN-LIMITATIONS.md)
and [benchmark method](docs/BENCHMARK-METHODOLOGY.md). See also
[architecture](ARCHITECTURE.md), [security](SECURITY.md), [roadmap](ROADMAP.md)
and [changes](CHANGELOG.md). Older version notes describe historical behavior.

## Ask SALT

Open **Ask SALT** in local Studio or run
`python salt_ask.py "How do I resume after load shedding?"`.
This optional documentation assistant runs on the CPU with bundled weights.
See [training, evaluation and limitations](docs/ASK.md).

## SALT Data

Use SALT inside another app to save settings, queue device readings and import
CSV records offline. Run `python salt_data.py demo` to see a shop stock file
pause, resume and report duplicate or invalid entries. See the
[application library](docs/SERVICES.md) and [CSV guide](docs/DATA.md).

## SALT Monitor and Connect

**SALT** is a library of tools from Khoding Technologies. Apps can use it to
process data, pass messages between products, search documents and resume
interrupted work on one computer.

**Try the offline demo on Windows.** With Python 3.10+ installed, double-click
**Start-SALT-Demo.cmd** in the downloaded project. A fictional shop finds its
lowest stock item, sends a staff alert and looks up the reorder procedure.
The report opens locally in your browser. [See how to connect your own products](docs/PLATFORM.md).

Run `python salt_kit.py demo` for a text summary. The [platform guide](docs/PLATFORM.md)
covers project generation, health checks, integration, batching and offline embeddings.

## SALT Compute and Cache

Calculate several totals in a single pass, reuse recent reports after an app
restart and embed repeated text once per batch. Try `python salt_kit.py demo`.
Compare small and large workloads on your computer with `python benchmark_compute.py`.
See the [Compute and Cache guide](docs/COMPUTE.md) for code and limits.

## SALT Structure, Pipeline and Bridge

Run `python salt_kit.py showcase` or double-click **Start-SALT-Pipelines.cmd**
on Windows. See a fictional shop answer a sales question and a machine gateway
queue a fault alert. [Build your first workflow](docs/PIPELINES.md) with
Python records, SQLite, optional Pandas, Node.js or PowerShell.

## Visual workflow builder

With Python 3.10+ installed on Windows, double-click **Start-Builder.cmd**.
Change sample sales, test a device alert or build a local pipeline using
drag and drop. [Read the walkthrough](docs/BUILDER.md).

## SALT Automate

Choose **Automate** in the builder to keep a workflow running on a timer or
when its input file changes. [Try the machine alert demo](docs/AUTOMATE.md)
and see how to pause, inspect or recover a run on your own computer.

## SALT Connectors

Open **Start-Builder.cmd**, choose **Branch sales**, then **Connectors**.
Name the inbox **shop** and choose **Create inbox**. Send
[the sample CSV](examples/connectors/sales.csv) and watch the workflow
answer a sales question. [Connect another app](docs/CONNECTORS.md) with
local webhooks, file drops, Python, REST, SQLite or SALT events.

## SALT Engine · streaming and performance

Double-click **Start-Engine.cmd** on Windows to benchmark one worker, two
requested workers and automatic mode using fictional orders. The local
report checks totals and compares throughput and process memory. Use
[the Engine guide](docs/ENGINE.md) to analyse a larger CSV directly or
feed texts into the offline embedding model in bounded batches.

## SALT Intelligence

Open **Start-Builder.cmd**, select **Ask SALT** and try “How can I search
my own documents?” Open the suggested example and select **Run test**.
Check the quoted passage and its source. The [Intelligence guide](docs/INTELLIGENCE.md)
explains how to ask the separate sales and document tools about your inputs.

## Verify two local apps

Open **Validate-Integration.cmd** on Windows. Watch a shop and an accounts
app reconcile 11 fictional orders over five days, including a restart and
a delayed retry. [See the example and optional Node client](examples/handoff/README.md).

<!-- KHODING-CORPORATE-FOOTER:BEGIN -->
---

<p align="center">
  <a href="https://github.com/khodingtech"><img src="docs/brand/khoding-technologies.webp" width="320" alt="Khoding Technologies official corporate logo"></a>
</p>

<p align="center">
  <strong>Khoding Technologies</strong><br>
  South Africa
</p>

<p align="center">
  <strong>Contact &amp; enquiries</strong><br>
  <a href="mailto:khodingtechnologies@outlook.com">khodingtechnologies@outlook.com</a><br>
  <a href="tel:+27680813261">Call +27 68 081 3261</a> · <a href="https://wa.me/27680813261">WhatsApp</a><br>
  <a href="https://github.com/khodingtech">@khodingtech on GitHub</a><br>
  <a href="https://github.com/khodingtech?tab=repositories">Product portfolio</a> · <a href="LICENSE">Proprietary — all rights reserved</a>
</p>

<p align="center"><sub>Corporate identity: Khoding Technologies. The project is governed by its linked license; third-party materials retain their respective terms.</sub></p>
<!-- KHODING-CORPORATE-FOOTER:END -->
