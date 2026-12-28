# Changelog

## 2.0.0

- Bring the application services, built-in guide, data tools and workflow builder into the main runtime.
- Parse sales directly into integer cents and stream bounded CSV lines.
- Ship an offline Windows kit and a Python wheel with SHA-256 checksums.
- Read the [release notes](docs/RELEASE-2.0.0.md) before opening existing workspaces.

## 1.1.0+services.12 (reliability preview)

- Reject invalid sales deliveries as a unit and identify the first bad record.
- Check Boolean inputs before writing state. Warn about changed inbox files.
- Label all-row summaries and unique-key answers. Report duplicate counts.
- Expand the local guide vocabulary and verify the founder audit cases on Windows.
- Review [upgrade and rollback](docs/RELIABILITY.md) before reusing a workspace.

## 1.1.0

- Ship SALT Studio with offline monitoring, workflow diagrams, benchmarks, checkpoint recovery and verified backups.
- Keep the v1.0 checkpoint format and existing SDK defaults. See [installation and upgrade instructions](docs/RELEASE-1.1.0.md).

## 1.1.0.dev2 (Studio preview)

- Show live host usage, workflow dependencies and duration charts. Add dark mode and checkpoint retries from History.

## 1.1.0.dev1 (Studio preview)

- Add validated workload copies, persistent run summaries, isolated benchmarks and verified backup and restore controls.
- Add loopback-only Studio, a Windows launcher, local job controls, worker reports, workflow progress and paged outputs.
- Add optional supervisor and Flow stop signals. Existing API calls keep their prior defaults.

## 1.0.0

- First stable local runtime with serial and concurrent execution, Store, Flow and Python SDK v1.
- Preserve RC2 runtime behavior and checkpoint formats. Document lease timing and offline wheel verification.

## 1.0.0rc2 (release candidate)

- Reuse verified serial results and avoid redundant concurrent task insertion on resume.
- Add paired resume benchmarks and repeated recovery checks for growing Store files.

## 1.0.0rc1 (release candidate)

- Reject malformed serial and concurrent checkpoint rows on resume.
- Exercise bidirectional v0.9 compatibility, v0.6 rollback and Store stress on Windows.
- Keep the v1 workload, SDK and both Store schema versions unchanged.

## v0.9.0.dev0 (candidate)

- Add Python Client, local validation, a versioned JSON CLI, two example applications and isolated wheel compatibility checks.

## v0.8.0.dev0 (candidate)

- Add local Flow pipelines with dependency validation, bounded parallel steps and durable item checkpoints.

## v0.7.3.dev0 (candidate)

- Exercise four-worker crash recovery, live acknowledgments, snapshot resume and serial checkpoint costs on both Store layouts.

## v0.7.2.dev0 (candidate)

- Add an opt-in compact event layout for fresh databases and compare it against v0.7.1.

## v0.7.1.dev0 (candidate)

- Add atomic grouped acknowledgments, optional local WAL mode and a Store performance comparison.

## v0.7.0.dev0 (local review)

- Add stable execution_id to serial and concurrent reports.
- Add opt-in Store schema v1, transactionally recorded result events,
  acknowledgments, integrity verification, migration backup and restore to a new path.

## v0.6.0.dev0 (merged development baseline)

- Introduce an installable salt_runtime package and two console commands.
- Share operation dispatch, validation, output estimation and job identity.
- Preserve v1 state, the existing scripts and checkout imports. Keep src/
  and _salt_compat.py alongside the scripts. See [migration](docs/MIGRATION.md).

## v0.5.5 (merged development baseline)

- Admit bounded v1 workloads and finite execution settings before writing state.
- Exclude exhausted claims under the SQLite write lock. Honor live final
  attempts and reopen committed jobs without starting workers.
- Replace total-job deadlines with a monotonic progress watch. Detect large
  wall-clock shifts and malformed lease state.
- Bound serial recomputation at the transaction boundary. A zero setting still
  permits one in-flight computation.
- Remove result payloads and raw worker stderr from failure reports.
- Add fault tests and a paired reliability benchmark.

Read the [compatibility notes](docs/MIGRATION.md) before upgrading.

## v0.5.4 baseline

Commit 20f65fb introduced execution telemetry, optional adaptive batches,
automatic worker selection and balanced scheduling. FIFO remained the default.
