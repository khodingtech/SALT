# SALT Intelligence · 1.1.0+services.12 preview

## Which tool fits the job?

**SALT Engine** reads a large CSV in blocks and calculates summaries without importing the whole file into a database. Start-Engine.cmd compares worker settings on fictional orders. Automatic mode uses a workload sample and local resource checks.

**SALT Connectors** accepts small CSV, single-sheet Excel and JSON deliveries. Open Branch sales, choose Connectors and create an inbox. Each new filename or delivery ID identifies a delivery. Use the local Engine for CSV files above the 256 KiB inbox limit.

**SALT Connect** registers local products and the methods each may call. A host application can relay events between products. It acknowledges the original event after the destination accepts it.

**SALT Monitor** reports local database health, disk space, pending events and available host measurements. In Python use app.monitor.snapshot() on a SALT instance. The offline guide itself cannot read live measurements.

**SALT Automate** saves a private workflow copy with its inputs and runs it on a timer or file change. The computer must be awake and Studio or a worker running. Closing the browser leaves the worker running.

**Branch sales** loads orders, calculates totals by branch and answers a sales question. Choose Run test for a temporary example. To repeat it, choose Automate. Real recurring sales feeds should use new records with unique order IDs.

**Machine alerts** saves a reading and queues a local maintenance event only if the fault flag is true. Run test uses temporary data. This workflow cannot control a real pump or send an external notification.

**Document search** indexes a sample passage and returns relevant sentences with source and part numbers. Edit the passage and question before Run test. Each test uses temporary storage. For persistent search use app.rag.index and app.rag.answer.

**Embeddings** convert text into sparse numeric vectors. SALT's lexical model uses words and neighbouring word pairs. For many texts, app.engine.embed_stream yields vectors in input order without loading every result into memory.

**SALT Structure** generates an organised project with a local configuration, inputs, a workflow and tests. With the wheel installed run salt-kit init my-shop --template business in a writable folder.

**SALT Pipeline** chains reviewed operations using references to earlier outputs. Build a sequence visually in Studio. Check steps validates its structure. Run test tries the current inputs in temporary storage.

**SALT Bridge** lets other languages call SALT through JSON requests to a local Python process. The repository contains Node.js and PowerShell clients. The host controls which products and methods are available.

**SALT Data** imports Python records, CSV, read-only SQLite queries and optional Pandas DataFrames. It validates data against a schema and stores accepted rows locally. A unique text key identifies each record.

**SALT Compute** calculates grouped summaries for up to eight numeric columns in one scan. Optional cached reports are tied to the dataset revision. New accepted rows change that revision.

**Software integration** lets a developer add processing, offline search or automation to an existing program. A shop can analyse orders. A machine gateway can queue fault alerts. A support application can search its own handbook.

**SALT Intelligence** combines an offline guide trained on reviewed SALT answers, template suggestions, document retrieval and calculations on accepted data. The guide cannot inspect private data or run a workflow for you.

## Three ways to ask

1. Open **Start-Builder.cmd** from the checkout or **Start-SALT.cmd**
   in the portable kit. Select **Ask SALT**. Ask “What can I build with
   SALT?” or “How do I automate a sales report?” Expand **Source** to
   read the reviewed guide. The guide never runs a recommendation. Open
   a suggested example to load its sample steps and inputs.
2. Choose **Branch sales**. Under **Inputs** ask “How much did we sell
   in Acornhoek?” Click **Run test**. The three fictional orders give
   Acornhoek 2100.50. Try “How many orders per branch?” for row counts
   or “Which branch sold the most?” for the highest total sales amount.
   Change one order, run again and compare. Each test starts fresh.
3. Select **Document search**. Leave the sample text in place and try
   “Do returns require a receipt?” Click **Run test**. The answer quotes
   the matching sentence with the source and passage number. Try “Do
   returns require a passport?” to see how SALT handles missing evidence.

## Integrating the library

The same Python services work without Studio. The wheel includes the
guide and its evidence. Use a new folder for this fictional example.
The Python pipeline keeps its data between calls.

```python
from salt_runtime import SALT
from salt_runtime.services.structure import template

app = SALT("intelligence-example")
print(app.ask("How can I search my own documents?"))
report = app.pipeline(*template("business"))
if report["ok"]:
    print(app.data.answer("orders", "Average sales in Acornhoek"))
app.rag.index("store-guide", "Stock is checked on Fridays.")
print(app.rag.answer("When is stock checked?"))
```

The JSON bridge supports ask, data.answer and rag.answer when the host
allows them. A recommendation adds a workflow key with the value business,
machine or documents. Use it only to select a reviewed template. Ask for
confirmation before replacing edits. A document starter can also be created
with `salt-kit init my-guide --template documents` in an installed environment.

## Boundaries

- The offline guide covers 48 reviewed topics. The [training guide](ASK.md)
  explains the small word model and its checks. It does not learn from user
  data, browse the web or inspect live systems. A wrong topic is possible.
- Data questions use a small English grammar and exact arithmetic. Use the
  real dataset name or rows for counts. “In” expects a single unambiguous
  branch name. “Sold the most” means highest total sales, with all ties
  shown. The rows field counts all accepted rows scanned. The count on
  each returned value describes that group. Check the rejected input and
  unfinished import counts. There is no date filtering or forecasting.
- Document answers are extracted from the supplied text. The reader tries
  simple singular and plural forms and looks for one sentence containing
  the significant query words. Up to two sentences can be quoted. Context
  can contain related passages even when the answer is null. No answer
  means no sufficient match was found in the candidates. Word overlap
  cannot prove meaning, truth or currency. Read the quoted source.
- Use only material you have permission to process. Workflows, inputs,
  reports and indexed data can be plaintext. Use private local folders.
