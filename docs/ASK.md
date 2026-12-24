# Ask SALT preview

Ask SALT is a small offline guide to this checkout. It retrieves a SALT passage,
then a CPU-only neural model explains it. This is retrieval-augmented generation (RAG).
It needs no GPU, network, API key, subscription, package install or downloaded model.
It cannot see your jobs, diagnose your live machine or run commands.
Questions stay local. The assistant does not save them or learn from chats.

## Try it

Open Start-Studio.cmd on Windows and select Ask SALT. Try one English question
at a time. Expand the source below the answer to inspect the supporting lines.
The Studio page runs locally. The separate hosted founder dashboard stays unchanged.

From the project folder in PowerShell:

```powershell
python salt_ask.py "What does SALT do?"
python salt_ask.py "How can I continue after load shedding?"
python salt_ask.py --json "How do I create a backup?"
```

In an installation built from this branch use salt-ask or import
`from salt_runtime.ask import ask` and call `ask("What is Flow?")`.
An unknown question returns a null source and topic.

## Teach a new topic

Edit tools/ask_examples.py. Add a unique topic, file path, inclusive line
range, short reviewed answer and example questions separated by pipes.
Run python tools/train_ask.py from the project folder and restart Studio.
Training replaces the bundled model only after it reproduces all targets.
Review source lines before training, particularly after documentation edits.
Use only reviewed project material. The exported model contains source text.
Do not include private workloads, secrets or customer information.

## What the model learns

This preview has a small, deliberately finite answer vocabulary. Each of 32
reviewed source passages has one plain-English explanation. The retriever uses
question examples, document words and inverse document frequency to select
a passage. It declines weak or close matches. The selected passage ID indexes
a learned embedding. The generator combines that vector with learned position
and previous-word embeddings in a 32-unit tanh layer. It predicts the next
word through a binary tree. Training uses teacher forcing and stochastic
gradient descent with a fixed seed. Only Python's standard library is needed.

The model is designed to reproduce the reviewed explanations. It cannot
write a new explanation for a document it has never been trained on. If
generated text differs from the reviewed target's digest, the reader returns
the original excerpt. A wrong passage can still produce an irrelevant answer.
Always check the citation. Ask one question at a time and try the exact
feature name if a longer question fails. Rebuilding or updating the checkout
does not automatically retrain the model.

The model and index inputs are bundled as plain JSON. Loading happens on the
first question. No code is executed from a model file. Training is explicit
and uses the source checkout. The assistant has no access to the Studio
model object through its question interface. It does not change job identity,
checkpoint storage or worker operations.

## Verification

Run these commands from the repository root.

```powershell
python -B -m unittest discover -s tests -p test_ask.py -v
python -B -m unittest discover -s tests -v
python benchmark_ask.py
```

The benchmark measures topic selection or refusal across 60 development cases.
These questions were used to refine retrieval. The result is not an estimate
of accuracy on new questions. In a separate informal check, longer wording
such as "What happens if the laptop loses power?" could go unanswered. Try
"How do I resume after a power cut?" instead. Only topics with reviewed
examples are covered, even if another guide mentions the feature.

Reference measurement on Linux with Python 3.12, CPU only, for this preview:

- 30,336 parameter slots, 20 training epochs and about 0.7 CPU seconds to train.
- 250,756 bytes for the model, retrieval questions and source excerpts.
- About 1.31 MiB peak Python allocations traced during the first question
  after imports. The interpreter, Studio and operating system use additional RAM.
- About 0.4 ms median CPU time per warm query across this mix of answers and
  refusals. This excludes process startup, browser rendering and network time.

These numbers describe the development host. Measure again on the target
laptop. This branch is an experiment based on 1.1.0, with no new release tag.
