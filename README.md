# SALT

**SALT** is an experimental, offline-first software runtime developed under Khoding Technologies.

## Mission
Explore dependable local computing for software operating with limited connectivity and constrained hardware. This is an early engineering prototype, not yet a novel or production-ready technology.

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

## v0.5.5 reliability candidate

Local review build. Python 3.10+ and SQLite, with no mandatory third-party
packages. Keep all five runtime files together. Run from this directory.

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
