# SALT roadmap

The founder reviews each milestone before publication or advancement.
The runtime, Store, Flow and Python SDK shipped in 1.0.0. Studio shipped in 1.1.0.
The services.12 branch is a preview of local integrations, workflows, compute,
data and retrieval. The table below records the original milestone proposals.

## Current priorities

1. Run the [reliability checks](docs/RELIABILITY.md) on a Windows 11 laptop.
2. Reconcile existing orders, demonstrate recovery and qualify the proposed merge.
3. Measure one shop handoff and reuse it in a second product before planning 2.0.
   Sync and Mesh remain proposals. No cloud account is required.

## Original milestones

| Milestone | Qualification focus |
|---|---|
| v0.5.5 | Bounded inputs, atomic attempts, supervisor safety, fault tests, Windows qualification |
| v0.6 | Installable modular package, allowlisted operations and legacy entry points |
| v0.7 Store | Versioned state, events, backups and tested restoration |
| v0.8 Flow | Versioned dependency graphs, checkpoints and recovery |
| v0.9 SDK | Python integration, stable CLI, local API |
| v1.0 | Stable runtime after release qualification |
| v1.1 Studio | Local browser preview with live data, cancellation and resume |
| v1.2 Compute | Calibration reuse, resource budgets and measured scheduling |
| v1.3 Sync | Coordinator, deduplication and explicit conflict handling |
| v1.4 Mesh | Authenticated and explicitly paired LAN devices |
| v1.5 AI | Optional local CPU inference and task-boundary recovery |
| v2.0 | Unified platform after integration validation |

Shield security requirements apply to each milestone. The retail demonstration
requires recoverable storage, workflows, developer APIs and synchronization.
Use simulated sales only.
